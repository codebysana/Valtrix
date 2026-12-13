"""All external networks are mocked and dashboard writes use temporary databases."""
from unittest.mock import Mock, MagicMock

import pytest
import requests

import config
import db
import monitor
import notifier
from tools.scraper import ScrapeResult


@pytest.fixture
def msg():
    return notifier.Message(1, 269, "Shop", "Brush set", 315, 280, "Rs. 268 (margin 25.37%)",
                            "Margin theek hai.", "https://example.org/item")


@pytest.fixture
def post(monkeypatch):
    for key, value in {
        "TELEGRAM_ENABLED": True, "TELEGRAM_BOT_TOKEN": "123:" + "x"*35,
        "TELEGRAM_CHAT_ID": "-123",
    }.items():
        monkeypatch.setattr(config, key, value)
    mock = Mock()
    mock.return_value.status_code = 200
    mock.return_value.json.return_value = {"ok": True, "result": {"message_id": 7, "chat": {"id": -123}}}
    monkeypatch.setattr(requests, "post", mock)
    monkeypatch.setattr(notifier.time, "sleep", Mock())
    return mock


def test_telegram_payload_and_no_email(post, msg, monkeypatch):
    email = Mock()
    monkeypatch.setattr(notifier.Email, "send", email)
    assert notifier.deliver(msg) == "telegram_accepted"
    email.assert_not_called()
    assert post.call_args.args == ("https://api.telegram.org/bot"+config.TELEGRAM_BOT_TOKEN+"/sendMessage",)
    kwargs = post.call_args.kwargs
    assert kwargs["timeout"] == (5, 15) and kwargs["allow_redirects"] is False
    assert kwargs["json"]["text"] == msg.text()
    assert kwargs["json"]["chat_id"] == "-123"


def test_invalid_chat(monkeypatch, post, msg):
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "missing")
    assert not notifier.Telegram().send(msg)
    post.assert_not_called()


def test_fallback_smtp(post, msg, monkeypatch):
    post.return_value.status_code = 401
    smtp = MagicMock()
    monkeypatch.setattr(notifier.smtplib, "SMTP", smtp)
    for key, value in {
        "SMTP_HOST": "smtp.example.org", "SMTP_ENABLED": True, "SMTP_USER": "demo",
        "SMTP_PASSWORD": "offline", "SMTP_FROM": "from@example.org", "SMTP_TO": "to@example.org",
    }.items():
        monkeypatch.setattr(config, key, value)
    assert notifier.deliver(msg) == "email_accepted"
    server = smtp.return_value.__enter__.return_value
    server.starttls.assert_called_once()
    server.login.assert_called_once()
    server.send_message.assert_called_once()
    assert "Price drop alert" in server.send_message.call_args.args[0].get_content()
    assert "verified" in notifier.verify_email()
    server.send_message.assert_called_once()
    post.side_effect = requests.ConnectTimeout()
    from dataclasses import replace
    assert notifier.deliver(replace(msg, price_pkr=320)) == "email_accepted"
    mail = server.send_message.call_args.args[0]
    assert mail["Subject"] == "Price increase"
    assert mail["From"] == config.SMTP_FROM and mail["To"] == config.SMTP_TO


def test_connection_test_only(post):
    assert notifier.Telegram().send(notifier.ConnectionTest())
    assert "connection test" in post.call_args.kwargs["json"]["text"]


def test_telegram_throttle(post, msg):
    limited = Mock(status_code=429)
    limited.json.return_value = {"parameters": {"retry_after": 2}}
    post.side_effect = [limited, post.return_value]
    assert notifier.deliver(msg) == "telegram_accepted"
    notifier.time.sleep.assert_called_once_with(2)


def test_bot_cannot_be_its_own_recipient(monkeypatch, post, msg):
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "123")
    assert "bot itself" in notifier.verify_sender()
    assert not notifier.Telegram().send(msg)
    post.assert_not_called()


@pytest.mark.parametrize("exc, attempts", [(requests.ConnectTimeout, 2), (requests.ReadTimeout, 1)])
def test_safe_retries(post, msg, exc, attempts):
    post.side_effect = exc()
    assert notifier.deliver(msg) == "dashboard"
    assert post.call_count == attempts


def test_bad_response_and_smtp_error(monkeypatch, post, msg):
    post.return_value.json.return_value = {}
    monkeypatch.setattr(notifier.Email, "send", Mock(side_effect=OSError()))
    assert notifier.deliver(msg) == "dashboard"


def test_real_monitor_deduplicates_across_restarts(monkeypatch, tmp_path, post):
    path = tmp_path / "alerts.db"
    with db.database(path) as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "seller", "brushes", 280, None, 20)
        cid = db.add_competitor(conn, pid, "test", "example.org", "Shop")
        db.save_price(conn, cid, 315, True, "2026-12-01T00:00:00Z")
    for day, amount in enumerate([269, 315, 269, 250], start=2):
        current = ScrapeResult("test", "example.org", "brushes", amount, "PKR", True,
                               f"2026-12-{day:02}T00:00:00Z")
        monkeypatch.setattr(monitor, "collect", lambda urls: {"test": current})
        with db.database(path) as conn:
            monitor.run_monitor(conn)
    assert post.call_count == 3
    with db.database(path) as conn:
        alerts = db.recent_alerts(conn)
        assert [r["price_pkr"] for r in alerts] == [250, 269]
        assert "Suggested: pending" in alerts[0]["message"]
        assert alerts[0]["status"] == "telegram_accepted"


def test_offline_dashboard_only(tmp_path, msg):
    with db.database(tmp_path / "alerts.db") as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "seller", "brushes", 280)
        db.add_competitor(conn, pid, msg.url, "example.org")
        dashboard = notifier.Dashboard(conn)
        assert dashboard.send(msg)
        assert not dashboard.send(msg)
        assert notifier.deliver(msg) == "dashboard"
        assert db.recent_alerts(conn)[0]["message"] == msg.text()

def test_direct_watch_changes_both_directions(post, tmp_path, monkeypatch):
    import dashboard
    monkeypatch.setattr(config, "DB_FILE", tmp_path / "watch.db")
    with db.database(config.DB_FILE) as conn:
        db.init_db(conn)
        for i, value in enumerate([1000, 1010, 1000, 990, 990, 930], 1):
            row = ScrapeResult("link", "store", "Item", value, "PKR", True, f"2026-01-0{i}T00:00:00Z")
            if i == 1:
                db.add_watch(conn, row, "Item", "Store", "Brand")
                continue
            monkeypatch.setattr(monitor, "collect", lambda urls: {"link": row})
            monitor.run_monitor(conn)
            monitor.run_monitor(conn)
    assert post.call_count == 4
    assert "Price update" in post.call_args_list[0].kwargs["json"]["text"]
    snapshot = dashboard.snapshot()
    assert snapshot["product"]["direct"]
    assert snapshot["product"]["price_pkr"] == 1000
    assert snapshot["product"]["current"] == 930
    assert len(snapshot["feed"]) == 4
    assert all(r["outcome"] == "telegram_accepted" for r in snapshot["feed"])


def test_sender_verification_does_not_send_or_expose_token(post, monkeypatch):
    post.return_value.json.side_effect = [
        {"ok": True, "result": {"is_bot": True}}, {"ok": True, "result": {"id": -123}}]
    assert "verified" in notifier.verify_sender()
    assert [call.args[0].split("/")[-1] for call in post.call_args_list] == ["getMe", "getChat"]
    post.return_value.status_code = 401
    note = notifier.verify_sender()
    assert "rejected" in note and config.TELEGRAM_BOT_TOKEN not in note
