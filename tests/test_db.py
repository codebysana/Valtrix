"""Synthetic test data stays in pytest's temporary folder."""
import json
import sqlite3

import pytest

import db


@pytest.fixture
def approval(tmp_path):
    path = tmp_path / "example.approved.json"
    data = {
        "product": {"url": "https://example.org/seller", "title": "Seller's set", "price_pkr": 280},
        "listings": [
            {"url": f"https://example.org/{i}", "site": "example.org", "keep": True,
             "price_pkr": price, "in_stock": None, "currency": "PKR",
             "scraped_at": "2026-12-12T15:46:49Z"} for i, price in enumerate([315, 313])
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_reimport_after_reopen(tmp_path, approval):
    path = tmp_path / "test.db"
    with db.database(path) as conn:
        db.init_db(conn)
        product = db.import_approved(conn, approval, 200, 20)
    with db.database(path) as conn:
        db.init_db(conn)
        assert db.import_approved(conn, approval) == product
        seller, = db.get_products(conn)
        assert (seller["cost_price"], seller["min_margin_pct"]) == (200, 20)
        first, second = db.get_competitors(conn, product)
        assert db.get_last_price(conn, first["id"]) == 315
        assert db.get_last_price(conn, second["id"]) == 313
        assert len(db.get_price_history(conn, first["id"])) == 1


def test_history_orders_by_original_time(tmp_path):
    with db.database(tmp_path / "test.db") as conn:
        db.init_db(conn)
        product = db.add_product(conn, "a", "Sample", 280)
        cid = db.add_competitor(conn, product, "b", "example.org")
        assert db.get_last_price(conn, cid) is None
        assert db.save_price(conn, cid, 300, True, "2026-12-12T20:00:00+05:00")
        assert not db.save_price(conn, cid, 300, True, "2026-12-12T15:00:00Z")
        db.save_price(conn, cid, 310, None, "2026-12-12T14:00:00Z")
        db.save_price(conn, cid, 310, False, "2026-12-12T14:30:00Z")
        rows = db.get_price_history(conn, cid)
        assert [r["in_stock"] for r in rows] == [None, 0, 1]
        assert db.get_last_price(conn, cid) == 300


def test_invalid_import_rolls_back(tmp_path, approval):
    path = tmp_path / "test.db"
    with db.database(path) as conn:
        db.init_db(conn)
        product = db.import_approved(conn, approval, 180, 20)
    data = json.loads(approval.read_text())
    data["listings"][1]["price_pkr"] = 0
    approval.write_text(json.dumps(data))
    with pytest.raises(ValueError), db.database(path) as conn:
        db.import_approved(conn, approval, 250, 10)
    with db.database(path) as conn:
        assert db.get_products(conn)[0]["cost_price"] == 180
        assert len(db.get_competitors(conn, product)) == 2


def test_changed_approval_preserves_history(tmp_path, approval):
    with db.database(tmp_path / "test.db") as conn:
        db.init_db(conn)
        product = db.import_approved(conn, approval)
        first, second = db.get_competitors(conn, product)
        data = json.loads(approval.read_text())
        data["listings"].pop()
        approval.write_text(json.dumps(data))
        db.import_approved(conn, approval)
        assert db.get_competitors(conn, product) == [first]
        assert db.get_last_price(conn, second["id"]) == 313


def test_rejects_invalid_data(tmp_path):
    with db.database(tmp_path / "test.db") as conn:
        db.init_db(conn)
        with pytest.raises(sqlite3.IntegrityError):
            db.add_competitor(conn, 999, "x", "example.org")
        with pytest.raises(ValueError):
            db.add_product(conn, "a", "set", 280, 190, 100)
        with pytest.raises(ValueError):
            db.import_approved(conn, tmp_path / "sample.pending.json")
        with pytest.raises(ValueError):
            db.save_price(conn, 1, 300, True, "2026-12-12T12:00:00")
