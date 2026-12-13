"""Exercise demo and live views against isolated products without network access."""
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

import config
import db
import demo
import monitor
import notifier
import pricing


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_FILE", tmp_path / "live.db")
    monkeypatch.setattr(config, "MONITOR_LOCK", tmp_path / "lock")
    monkeypatch.setattr(config, "CREDIT_LOG_FILE", tmp_path / "credits.csv")
    monkeypatch.setattr(config, "REVIEW_DIR", tmp_path / "reviews")
    for module, name in [(monitor, "collect"), (notifier, "deliver"), (pricing, "explain")]:
        monkeypatch.setattr(module, name, Mock(side_effect=AssertionError("Unexpected external call")))


def test_offline_demo(isolated):
    with db.database(":memory:") as conn:
        db.init_db(conn)
        demo.seed(conn)
        product = db.get_products(conn)[0]
        listings = db.get_competitors(conn, product["id"])
        assert all(len(db.get_price_history(conn, c["id"])) == 14 for c in listings)
        for i in range(2):
            results = demo.observations(conn, product["id"])
            checks = monitor.run_monitor(conn, product_id=product["id"], demo_results=results)
            if i == 0:
                assert checks[0].recommendation.decision.suggested == 268
        assert len(db.product_alerts(conn, product["id"])) == 1
    assert not config.DB_FILE.exists()


def test_dashboard_clicks(isolated):
    app = AppTest.from_file(str(Path(config.BASE_DIR, "replay.py")), default_timeout=30).run()
    assert not app.exception
    button = next(b for b in app.button if b.label == "Run check now")
    button.click().run()
    assert not app.exception
    assert "1 price drop" in app.success[0].value
    next(b for b in app.button if b.label == "Run check now").click().run()
    assert "0 new observations" in app.success[0].value
    next(b for b in app.button if b.label == "Reset demo").click().run()
    assert not app.exception and not config.DB_FILE.exists()



def test_live_add_review_and_approve(isolated, monkeypatch):
    from tools import finder

    app = AppTest.from_file(str(config.BASE_DIR / "replay.py"), default_timeout=30).run()
    app.segmented_control[0].set_value("Live").run()
    assert not app.exception
    next(b for b in app.button if b.label == "Add product").click().run()
    app.text_input[0].set_value("https://www.daraz.pk/products/brush-i321.html")
    app.text_input[1].set_value("13 pcs makeup brush set")
    app.number_input[0].set_value(280)
    next(b for b in app.button if b.label == "Save product").click().run()
    assert not app.exception
    with db.database(config.DB_FILE) as conn:
        product, = db.get_products(conn)
    assert product["price_pkr"] == 280
    monkeypatch.setattr(finder, "search", lambda q: [])
    monkeypatch.setattr(finder, "evaluate", lambda product, links: [{
        "url": "https://www.daraz.pk/products/set-i987.html", "site": "daraz.pk",
        "seller": "Test Shop", "title": product.title, "price_pkr": 305, "keep": True,
        "in_stock": True, "currency": "PKR", "reason": "test match",
        "scraped_at": "2026-12-12T12:00:00Z",
    }])
    next(b for b in app.button if b.label == "Search with Olostep").click().run()
    assert not app.exception
    app.checkbox[0].check()
    next(b for b in app.button if b.label == "Approve selected listings").click().run()
    assert not app.exception
    with db.database(config.DB_FILE) as conn:
        listing, = db.get_competitors(conn, product["id"])
        assert db.get_last_price(conn, listing["id"]) == 305


def test_live_check_is_scoped_to_selected_product(isolated, monkeypatch):
    from tools.scraper import ScrapeResult

    with db.database(config.DB_FILE) as conn:
        db.init_db(conn)
        ids = []
        for n in (1, 2):
            pid = db.add_product(conn, f"product-{n}", f"Item {n}", 280)
            ids.append(db.add_competitor(conn, pid, f"listing-{n}", "example.org"))
        sample = ScrapeResult("listing-2", "example.org", "Test", 300, "PKR", True,
                              "2026-12-12T12:00:00Z")
        collect = Mock(return_value={"listing-2": sample})
        monkeypatch.setattr(monitor, "collect", collect)
        monitor.run_monitor(conn, product_id=pid)
        collect.assert_called_once_with(["listing-2"])
        assert db.get_last_price(conn, ids[0]) is None
        assert db.get_last_price(conn, ids[1]) == 300
        db.update_settings(conn, pid, 275, 200, 20)
        assert db.get_products(conn)[1]["cost_price"] == 200
        assert db.get_products(conn)[0]["cost_price"] is None


def test_site_starts_empty_without_demo(isolated):
    import dashboard

    app = AppTest.from_file(str(config.BASE_DIR / "dashboard.py"), default_timeout=30).run()
    assert not app.exception
    data = dashboard.snapshot()
    assert data["products"] == data["sellers"] == data["alerts"] == []
    assert data["product"] is data["lowest"] is data["suggestion"] is None


def test_site_comparison_uses_latest_in_stock_for_selected_product(isolated):
    import dashboard

    with db.database(config.DB_FILE) as conn:
        db.init_db(conn)
        first = db.add_product(conn, "first", "Other", 150)
        second = db.add_product(conn, "second", "Chosen", 400, None, 25)
        for i, stock in enumerate([None, False, True]):
            cid = db.add_competitor(conn, second, str(i), "store")
            db.save_price(conn, cid, 190, True, "2026-01-01T04:00:00Z")
            db.save_price(conn, cid, 300+i, stock, "2026-01-02T04:00:00Z")
    data = dashboard.snapshot(second)
    assert data["lowest"] == 302 and data["ceiling"] == 300
    assert data["suggestion"] is None
    assert dashboard.snapshot(first)["sellers"] == []
    with db.database(config.DB_FILE) as conn:
        db.update_settings(conn, second, 400, 270, 25)
    assert dashboard.snapshot(second)["suggestion"] == 360


def test_site_only_exposes_configuration_status(isolated, monkeypatch):
    import dashboard
    import json

    for key in ["TELEGRAM_BOT_TOKEN", "SMTP_PASSWORD", "SMTP_USER", "ANTHROPIC_API_KEY"]:
        monkeypatch.setattr(config, key, "private-sentinel")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "+1 (555) 555-0100")
    monkeypatch.setattr(config, "SMTP_TO", "")
    data = dashboard.snapshot()
    assert "private-sentinel" not in json.dumps(data)
    assert "TELEGRAM_CHAT_ID" in data["channels"][0][2]
    assert "SMTP_TO" in data["channels"][1][2]

def test_english_site_brands_and_paused_tracking(isolated, monkeypatch):
    import dashboard
    from tools.scraper import ScrapeResult

    with db.database(config.DB_FILE) as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "item", "Brush set", 299, 180, 20)
        for i, brand in enumerate(("No Brand", "Wanter", "wanter")):
            cid = db.add_competitor(conn, pid, str(i), "daraz.pk", brand=brand)
            db.save_price(conn, cid, 315, True, "2026-12-01T00:00:00Z")
        db.save_rules(conn, 10, "11:00", 3)
        db.set_state(conn, pid, "paused")
        collect = Mock(return_value={})
        monkeypatch.setattr(monitor, "collect", collect)
        assert monitor.run_monitor(conn) == []
        collect.assert_called_once_with([])
        db.set_state(conn, pid, "active")
        collect.return_value = {"0": ScrapeResult("0", "daraz.pk", "Brush set", 300,
                                                 "PKR", True, "2026-12-02T00:00:00Z")}
        assert monitor.run_monitor(conn)[0].status == "saved"
    data = dashboard.snapshot()
    assert [b.lower() for b in data["brands"]] == ["wanter"]
    assert "margin" in data["reason"]
    assert data["threshold"] == 10 and data["cap"] == 3 and data["clock"] == "11:00"
    assert len(data["logs"]) == 3
    with db.database(config.DB_FILE) as conn:
        db.set_state(conn, pid, "removed")
    assert dashboard.snapshot()["products"] == []
    assert dashboard.snapshot()["archived"][0]["id"] == pid
    with db.database(config.DB_FILE) as conn:
        db.set_state(conn, pid, "active")
    assert dashboard.snapshot()["lowest"] == 300


def test_alert_details_keep_original_message_out_of_english_view(isolated):
    import dashboard
    from tools.scraper import ScrapeResult

    with db.database(config.DB_FILE) as conn:
        db.init_db(conn)
        pid = db.add_product(conn, "item", "Item", 500, 200, 20)
        cid = db.add_competitor(conn, pid, "link", "store")
        db.save_price(conn, cid, 400, True, "2026-12-01T00:00:00Z")
        row = ScrapeResult("link", "store", "Item", 350, "PKR", True, "2026-12-02T00:00:00Z")
        monitor.run_monitor(conn, demo_results={"link": row})
    alert, = dashboard.snapshot()["alerts"]
    assert alert["previous"] == 400 and alert["price_pkr"] == 350
    assert alert["suggested"] and alert["explanation"] and "message" not in alert
