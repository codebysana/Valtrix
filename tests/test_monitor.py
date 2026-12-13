"""Synthetic prices are written only to temporary SQLite databases."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import config
import credits
import db
import monitor
from tools import batch
from tools.scraper import ScrapeResult

URL = "https://www.daraz.pk/products/test-i123.html"
STAMP = "2026-12-12T12:00:00Z"


@pytest.fixture
def tracked(tmp_path):
    with db.database(tmp_path / "test.db") as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "seller", "Test", 300)
        cid = db.add_competitor(conn, pid, URL, "daraz.pk")
        db.save_price(conn, cid, 1000, True, "2026-12-11T12:00:00Z")
        yield conn, db.get_competitors(conn, pid)[0]


def result(price, stock=True, stamp=STAMP):
    return ScrapeResult(URL, "daraz.pk", "Test", price, "PKR", stock, stamp)


@pytest.mark.parametrize("price, status", [
    (970, "DROP"), (971, "saved"), (1000, "saved"), (1010, "saved"),
    (400, "DROP"), (1600, "saved"),
])
def test_boundaries(tracked, price, status):
    conn, row = tracked
    check = monitor.compare(conn, row, result(price), Decimal("3"))
    assert check.status == status
    assert db.get_last_price(conn, row["id"]) == price


@pytest.mark.parametrize("observation", [
    None, result(0), result(-3), result(900, False), result(399), result(1601),
    result(900, stamp="2026-12-10T10:00:00Z"),
])
def test_false_alarm_preserves_baseline(tracked, observation):
    conn, row = tracked
    check = monitor.compare(conn, row, observation, Decimal(3))
    assert check.status.startswith("skipped")
    assert len(db.get_price_history(conn, row["id"])) == 1


def test_duplicate_and_custom_threshold(tracked, monkeypatch):
    conn, row = tracked
    monkeypatch.setattr(monitor, "collect", lambda urls: {URL: result(960)})
    assert monitor.run_monitor(conn, 4.01)[0].status == "saved"
    assert monitor.run_monitor(conn)[0].status.startswith("skipped")
    assert len(db.get_price_history(conn, row["id"])) == 2


def test_first_observation(tracked):
    conn, row = tracked
    pid = db.add_product(conn, "another-seller", "Test", 300)
    db.add_competitor(conn, pid, URL, "daraz.pk")
    new = db.get_competitors(conn, pid)[0]
    assert monitor.compare(conn, new, result(300), Decimal(3)).status == "baseline"


@pytest.mark.parametrize("threshold", [0, -1, 101, "NaN", "bad"])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError):
        monitor.threshold_pct(threshold)


@pytest.fixture
def sdk(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_FILE", tmp_path / "pages.json")
    monkeypatch.setattr(config, "CREDIT_LOG_FILE", tmp_path / "calls.csv")
    monkeypatch.setattr(credits, "_this_run", [])
    monkeypatch.setenv("OLOSTEP_API_KEY", "offline-test")
    client = Mock()
    monkeypatch.setattr(batch, "Olostep", client)
    return client.return_value.batches.create


def test_batch_partial_failure_out_of_order_and_cache(sdk):
    urls = [URL + str(i) for i in range(5)]
    page = SimpleNamespace(html_content='<span class="pdp-price_type_normal">Rs. 300</span>',
                           markdown_content="Rs. 300")
    good = SimpleNamespace(custom_id="item-3", retrieve=Mock(return_value=page))
    failed = SimpleNamespace(custom_id="item-0", retrieve=Mock(side_effect=TimeoutError()))
    sdk.return_value.id = "test"
    sdk.return_value.items.return_value = [good, failed]
    data = batch.collect(urls + [urls[0]])
    assert data[urls[3]].price_pkr == 300
    assert data[urls[0]] is None and data[urls[1]] is None
    assert batch.collect(urls) == data
    assert sdk.call_count == 1
    assert len(sdk.call_args.kwargs["urls"]) == 5
    assert credits.lifetime_total() == 5


def test_batch_timeout_does_not_resubmit(sdk):
    sdk.return_value.id = "timeout"
    sdk.return_value.items.side_effect = TimeoutError()
    urls = [URL + str(i) for i in range(5)]
    assert not any(batch.collect(urls).values())
    assert not any(batch.collect(urls).values())
    assert sdk.call_count == 1


def test_budget_prevents_batch(sdk, monkeypatch):
    monkeypatch.setattr(config, "CREDIT_BUDGET", 4)
    assert not any(batch.collect([URL + str(i) for i in range(5)]).values())
    sdk.assert_not_called()
