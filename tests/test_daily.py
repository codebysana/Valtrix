"""Exercise the scheduler without starting a persistent job or using real credentials."""
from datetime import datetime, timezone
from threading import Event, Thread
from unittest.mock import Mock

import pytest

import config
import credits
import daily
import db
import monitor
from tools.scraper import ScrapeResult


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    path = tmp_path / "monitor.db"
    open_database = db.database
    monkeypatch.setattr(db, "database", lambda: open_database(path))
    monkeypatch.setattr(config, "MONITOR_LOCK", tmp_path / "monitor.lock")
    monkeypatch.setattr(config, "MONITOR_LOG", tmp_path / "monitor.log")
    monkeypatch.setattr(config, "CREDIT_LOG_FILE", tmp_path / "credits.csv")
    monkeypatch.setattr(config, "MONITOR_TIME", "09:00")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(credits, "_this_run", [])
    monkeypatch.setattr(monitor, "collect", Mock(side_effect=AssertionError("Unexpected scrape")))


@pytest.mark.parametrize("clock", ["24:00", "09:60", "9:00", "noon", "09:00:10", ""])
def test_bad_clock(clock):
    with pytest.raises(ValueError):
        daily.daily_trigger(clock)


def test_daily_pakistan_time_and_next_day():
    trigger = daily.daily_trigger("09:00")
    before = datetime(2026, 12, 12, 3, 59, tzinfo=timezone.utc)
    first = trigger.get_next_fire_time(None, before)
    assert first.isoformat() == "2026-12-12T09:00:00+05:00"
    assert trigger.get_next_fire_time(first, first).isoformat() == "2026-12-13T09:00:00+05:00"


def test_preview_does_not_start_or_scrape(monkeypatch):
    serve = Mock()
    monkeypatch.setattr(daily, "serve", serve)
    assert monitor.main(["--next-run"]) == 0
    serve.assert_not_called()
    monitor.collect.assert_not_called()
    assert not config.MONITOR_LOCK.exists()


def test_manual_mode_and_duplicate_observations(monkeypatch):
    url = "https://example.org/test"
    with db.database() as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "demo", "Synthetic", 280)
        cid = db.add_competitor(conn, pid, url, "example.org")
        db.save_price(conn, cid, 315, True, "2026-12-11T12:00:00Z")
    page = ScrapeResult(url, "example.org", "Synthetic", 290, "PKR", True, "2026-12-12T12:00:00Z")
    monkeypatch.setattr(monitor, "collect", lambda urls: {url: page})
    assert monitor.main(["--once"]) == 0
    assert monitor.main([]) == 0
    with db.database() as conn:
        assert len(db.get_price_history(conn, cid)) == 2
        assert len(db.recent_alerts(conn)) == 1


def test_lock_prevents_overlap_and_releases():
    with daily.monitor_lock() as locked:
        assert locked
        assert monitor.main(["--once"]) == 0
        monitor.collect.assert_not_called()
    with daily.monitor_lock() as locked:
        assert locked


def test_schedule_wires_threshold_without_starting_it(monkeypatch):
    serve = Mock()
    check = Mock(return_value=0)
    monkeypatch.setattr(daily, "serve", serve)
    monkeypatch.setattr(daily, "enable_log", Mock())
    monkeypatch.setattr(monitor, "run_once", check)
    assert monitor.main(["--schedule", "--threshold", "5"]) == 0
    check.assert_not_called()
    trigger, callback = serve.call_args.args
    assert str(trigger.timezone) == "Asia/Karachi"
    callback()
    check.assert_called_once_with(5)


def test_real_scheduler_executes_one_immediate_test_and_stops():
    # Only this in-memory job is advanced. The app's schedule is never started.
    ran = Event()
    scheduler = daily.build_scheduler(daily.daily_trigger("09:00"), lambda: ran.set() or 0)
    job = scheduler.get_job("daily_price_monitor")
    assert job.max_instances == 1 and job.coalesce and job.misfire_grace_time == 3600
    job.modify(next_run_time=datetime.now(timezone.utc))
    thread = Thread(target=scheduler.start, daemon=True)
    thread.start()
    try:
        assert ran.wait(5)
    finally:
        if scheduler.running:
            scheduler.shutdown()
        thread.join(5)
    assert not thread.is_alive()


def test_credit_summary_is_per_run(monkeypatch):
    credits.record("scrape", "demo", 1)
    monkeypatch.setattr(monitor, "collect", lambda urls: {})
    assert monitor.main(["--once"]) == 0
    assert "0 across 0 call(s)" in credits.run_summary()
    assert credits.lifetime_total() == 1
