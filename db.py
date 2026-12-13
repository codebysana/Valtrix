"""SQLite storage for seller products, approved competitors and price history."""
from __future__ import annotations

import argparse
import json
import logging

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import config

log = logging.getLogger("db")


@contextmanager
def database(path: Path = config.DB_FILE) -> Iterator[sqlite3.Connection]:
    """Commit a successful operation, or undo its writes if any step fails."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        # Prevent orphan listings and prices on every connection.
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(conn: sqlite3.Connection) -> None:
    # Store the seller's own price separately from their cost and margin.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            url TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            price_pkr INTEGER NOT NULL CHECK(price_pkr > 0),
            cost_price INTEGER CHECK(cost_price >= 0),
            min_margin_pct REAL CHECK(min_margin_pct >= 0 AND min_margin_pct < 100)
        )
    """)
    # A listing can be tracked once per product. Inactive listings retain history.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS competitors (
            id INTEGER PRIMARY KEY,
            product_id INTEGER NOT NULL REFERENCES products(id),
            url TEXT NOT NULL,
            site TEXT NOT NULL,
            seller TEXT,
            brand TEXT,
            title TEXT,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0, 1)),
            UNIQUE(product_id, url)
        )
    """)
    # A cached response has the same scrape time and must count only once.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS prices (
            id INTEGER PRIMARY KEY,
            competitor_id INTEGER NOT NULL REFERENCES competitors(id),
            price_pkr INTEGER NOT NULL CHECK(price_pkr > 0),
            in_stock INTEGER CHECK(in_stock IN (0, 1)),
            scraped_at TEXT NOT NULL,
            UNIQUE(competitor_id, scraped_at)
        )
    """)


    # One permanent dashboard entry per competitor and new price, even across restarts.
    conn.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY,
            competitor_id INTEGER NOT NULL REFERENCES competitors(id),
            price_pkr INTEGER NOT NULL CHECK(price_pkr > 0),
            message TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'dashboard',
            UNIQUE(competitor_id, price_pkr)
        )
    """)


    # Direct watches use the first observation as a reference, never as seller input.
    conn.execute("""CREATE TABLE IF NOT EXISTS direct_watches (
        product_id INTEGER PRIMARY KEY REFERENCES products(id))""")
    # Keep workspace preferences separate from imported product data.
    conn.execute("""CREATE TABLE IF NOT EXISTS workspace (
        product_id INTEGER PRIMARY KEY REFERENCES products(id), state TEXT NOT NULL,
        ignored TEXT)""")
    # Store one rule set for both the dashboard and the monitor.
    conn.execute("""CREATE TABLE IF NOT EXISTS rules (
        id INTEGER PRIMARY KEY, threshold REAL, clock TEXT, cap INTEGER)""")
    # Keep check outcomes even when a price was rejected.
    conn.execute("""CREATE TABLE IF NOT EXISTS check_log (
        id INTEGER PRIMARY KEY, competitor_id INTEGER REFERENCES competitors(id),
        checked TEXT, previous INTEGER, current INTEGER, status TEXT,
        suggested INTEGER, margin REAL, reason TEXT, alert_id INTEGER REFERENCES alerts(id),
        delivery TEXT)""")


def rules(conn):
    # Load the saved settings, falling back to project defaults.
    row = conn.execute("SELECT threshold, clock, cap FROM rules WHERE id = ?", (1,)).fetchone()
    return dict(row) if row else dict(threshold=config.DROP_THRESHOLD_PCT,
                                      clock=config.MONITOR_TIME, cap=config.MAX_COMPETITORS)


def save_rules(conn, threshold, clock, cap):
    # Save validated settings for subsequent runs.
    conn.execute("INSERT OR REPLACE INTO rules VALUES (?, ?, ?, ?)", (1, threshold, clock, cap))


def direct_ids(conn):
    # Identify tracked URLs that do not belong to the seller.
    return {row[0] for row in conn.execute("SELECT product_id FROM direct_watches")}


def add_watch(conn, result, title, seller, brand):
    if result.currency != "PKR":
        raise ValueError("Expected a PKR listing.")
    # Keep a stable starting price on subsequent imports.
    existing = conn.execute("SELECT id FROM products WHERE url=?", (result.url,)).fetchone()
    if existing and existing["id"] not in direct_ids(conn):
        raise ValueError("This URL already belongs to a seller product.")
    pid = existing["id"] if existing else add_product(conn, result.url, title, result.price_pkr)
    # Direct watches are excluded from margin suggestions and competitor search.
    conn.execute("INSERT OR IGNORE INTO direct_watches VALUES (?)", (pid,))
    cid = add_competitor(conn, pid, result.url, result.site, seller, brand, result.title)
    save_price(conn, cid, result.price_pkr, result.in_stock, result.scraped_at)
    return pid


def workspace(conn):
    # Find paused products and ignored suggestions.
    return {r["product_id"]: dict(r) for r in conn.execute("SELECT * FROM workspace")}


def set_state(conn, pid, state, ignored=None):
    if state not in ("active", "paused", "removed"):
        raise ValueError("Unknown product state.")
    # Removing a product from the watchlist preserves its history for restoration.
    conn.execute("INSERT OR REPLACE INTO workspace VALUES (?, ?, ?)", (pid, state, ignored))


def log_check(conn, stamp, check):
    decision = check.recommendation.decision if check.recommendation else None
    # Store structured values so the UI can render English independently of message language.
    conn.execute("""INSERT INTO check_log (competitor_id, checked, previous, current,
        status, suggested, margin, reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (check.competitor_id, stamp, check.previous,
         check.current if type(check.current) is int and abs(check.current)<2**63 else None,
         check.status, decision.suggested if decision else None,
         float(decision.margin_pct) if decision else None, decision.reason if decision else None))


def record_change_delivery(conn, stamp, cid, status):
    # A non-threshold price change uses its own observation, not a drop reservation.
    conn.execute("UPDATE check_log SET delivery=? WHERE checked=? AND competitor_id=?",
                 (status, stamp, cid))


def link_alert(conn, cid, aid, delivery=None):
    # Associate this run with its alert or its duplicate suppression reason.
    conn.execute("""UPDATE check_log SET alert_id=?, delivery=? WHERE id=(
        SELECT MAX(id) FROM check_log WHERE competitor_id=? AND status=?)""",
        (aid, delivery, cid, "DROP"))


def activity(conn, pid):
    # Show only the selected product's checks and delivery outcomes.
    return [dict(r) for r in conn.execute("""SELECT l.*, c.site, c.seller, c.url
        FROM check_log l JOIN competitors c ON c.id=l.competitor_id
        WHERE c.product_id=? ORDER BY l.id DESC""", (pid,))]


def add_alert(conn: sqlite3.Connection, competitor_id: int, price_pkr: int,
              message: str) -> int | None:
    # Reserve this price in the same transaction as the observation before any send.
    cursor = conn.execute("""
        INSERT INTO alerts (competitor_id, price_pkr, message, created_at)
        VALUES (?, ?, ?, ?) ON CONFLICT(competitor_id, price_pkr) DO NOTHING
    """, (competitor_id, price_pkr, message, datetime.now(timezone.utc).isoformat()))
    return cursor.lastrowid if cursor.rowcount else None


def set_alert_status(conn: sqlite3.Connection, alert_id: int, status: str) -> None:
    # Record the outcome without changing the original message.
    conn.execute("UPDATE alerts SET status = ? WHERE id = ?", (status, alert_id))


def recent_alerts(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    # Read the newest dashboard messages first.
    return conn.execute("SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def product_alerts(conn: sqlite3.Connection, product_id: int, limit: int = 10) -> list[sqlite3.Row]:
    # Keep the alert feed separate for each product.
    return conn.execute("""
        SELECT a.*, c.seller, c.site FROM alerts a
        JOIN competitors c ON c.id = a.competitor_id
        WHERE c.product_id = ? ORDER BY a.id DESC LIMIT ?
    """, (product_id, limit)).fetchall()


def update_settings(conn: sqlite3.Connection, product_id: int, price: int,
                    cost: int | None, margin: float) -> None:
    check_rupees(price)
    if cost is not None:
        check_rupees(cost, 0)
    if not 0 <= margin < 100:
        raise ValueError("Minimum margin must be between 0 and 100%, excluding 100%.")
    # Edit pricing inputs without changing previous observations.
    conn.execute("""
        UPDATE products SET price_pkr = ?, cost_price = ?, min_margin_pct = ? WHERE id = ?
    """, (price, cost, margin, product_id))


def check_rupees(value: int, minimum: int = 1) -> None:
    if type(value) is not int or value < minimum:
        raise ValueError(f"Expected a whole PKR amount of at least {minimum}.")


def add_product(conn: sqlite3.Connection, url: str, title: str, price_pkr: int,
                cost_price: int | None = None, min_margin_pct: float | None = None) -> int:
    check_rupees(price_pkr)
    if cost_price is not None:
        check_rupees(cost_price, 0)
    if min_margin_pct is not None and not 0 <= min_margin_pct < 100:
        raise ValueError("Margin must be between 0 and 100%, excluding 100%.")
    # Re-importing without a cost or margin preserves the seller's previous settings.
    conn.execute("""
        INSERT INTO products (url, title, price_pkr, cost_price, min_margin_pct)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            title = excluded.title, price_pkr = excluded.price_pkr,
            cost_price = COALESCE(excluded.cost_price, products.cost_price),
            min_margin_pct = COALESCE(excluded.min_margin_pct, products.min_margin_pct)
    """, (url, title, price_pkr, cost_price, min_margin_pct))
    # Look up the same product ID after either an insert or an update.
    return conn.execute("SELECT id FROM products WHERE url = ?", (url,)).fetchone()["id"]


def add_competitor(conn: sqlite3.Connection, product_id: int, url: str, site: str,
                   seller: str | None = None, brand: str | None = None,
                   title: str | None = None) -> int:
    # Restore a re-approved listing without breaking its link to earlier prices.
    conn.execute("""
        INSERT INTO competitors (product_id, url, site, seller, brand, title)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(product_id, url) DO UPDATE SET
            active = 1, site = excluded.site, seller = excluded.seller,
            brand = excluded.brand, title = excluded.title
    """, (product_id, url, site, seller, brand, title))
    # Get the ID that links this competitor to its price history.
    row = conn.execute("SELECT id FROM competitors WHERE product_id = ? AND url = ?",
                       (product_id, url)).fetchone()
    return row["id"]


def utc_timestamp(scraped_at: str) -> str:
    """Comparable timestamps keep older responses from overwriting newer ones."""
    if scraped_at.endswith("Z"):
        scraped_at = scraped_at[:-1] + "+00:00"
    stamp = datetime.fromisoformat(scraped_at)
    if stamp.tzinfo is None:
        raise ValueError("The scrape timestamp needs a timezone.")
    return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")


def last_observation(conn: sqlite3.Connection, competitor_id: int) -> sqlite3.Row | None:
    # Use the newest available or unknown-stock price, excluding sold-out imports.
    return conn.execute("""
        SELECT price_pkr, scraped_at FROM prices
        WHERE competitor_id = ? AND in_stock IS NOT 0
        ORDER BY scraped_at DESC LIMIT 1
    """, (competitor_id,)).fetchone()


def save_price(conn: sqlite3.Connection, competitor_id: int, price_pkr: int,
               in_stock: bool | None, scraped_at: str) -> bool:
    """Return True for a new observation and False for a repeat."""
    check_rupees(price_pkr)
    if in_stock is not None and type(in_stock) is not bool:
        raise ValueError("Stock must be True, False or None.")
    utc = utc_timestamp(scraped_at)
    # Ignore only duplicate timestamps for the same competitor.
    cursor = conn.execute("""
        INSERT INTO prices (competitor_id, price_pkr, in_stock, scraped_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(competitor_id, scraped_at) DO NOTHING
    """, (competitor_id, price_pkr, in_stock, utc))
    return cursor.rowcount == 1


def get_last_price(conn: sqlite3.Connection, competitor_id: int) -> int | None:
    # Read the most recent observation, even when older records arrived later.
    row = conn.execute("""
        SELECT price_pkr FROM prices WHERE competitor_id = ?
        ORDER BY scraped_at DESC LIMIT 1
    """, (competitor_id,)).fetchone()
    return row["price_pkr"] if row else None


def get_price_history(conn: sqlite3.Connection, competitor_id: int) -> list[sqlite3.Row]:
    # Return chronological observations for one listing.
    return conn.execute("""
        SELECT scraped_at, price_pkr, in_stock FROM prices
        WHERE competitor_id = ? ORDER BY scraped_at
    """, (competitor_id,)).fetchall()


def get_products(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    # Show all seller products in the order they were added.
    return conn.execute("SELECT * FROM products ORDER BY id").fetchall()


def get_competitors(conn: sqlite3.Connection, product_id: int) -> list[sqlite3.Row]:
    # Only currently approved competitors should be checked.
    return conn.execute("""
        SELECT * FROM competitors WHERE product_id = ? AND active = 1 ORDER BY id
    """, (product_id,)).fetchall()


def import_approved(conn: sqlite3.Connection, path: Path, cost_price: int | None = None,
                    min_margin_pct: float | None = None) -> int:
    if not path.name.endswith(".approved.json"):
        raise ValueError("Select an approved list, not a pending or reviewed file.")
    data = json.loads(path.read_text(encoding="utf-8"))
    product = data["product"]
    if not data["listings"]:
        raise ValueError("The approval file contains no listings.")
    product_id = add_product(conn, product["url"], product["title"], product["price_pkr"],
                             cost_price, min_margin_pct)
    # Pause previous selections for this product, then restore the current choices.
    conn.execute("UPDATE competitors SET active = 0 WHERE product_id = ?", (product_id,))
    for item in data["listings"]:
        if item.get("keep") is not True or item["currency"] != "PKR":
            raise ValueError("Expected approved PKR listings only.")
        competitor_id = add_competitor(conn, product_id, item["url"], item["site"],
                                       item.get("seller"), item.get("brand"), item.get("title"))
        save_price(conn, competitor_id, item["price_pkr"], item["in_stock"], item["scraped_at"])
    return product_id


def show_summary(conn: sqlite3.Connection) -> None:
    products = get_products(conn)
    log.info("Products: %d", len(products))
    for product in products:
        log.info("%s | selling Rs %d | cost %s | margin %s%%", product["title"],
                 product["price_pkr"], product["cost_price"], product["min_margin_pct"])
        for row in get_competitors(conn, product["id"]):
            history = get_price_history(conn, row["id"])
            log.info("%s | %s | last Rs %s | observations %d", row["seller"] or row["url"],
                     row["site"], get_last_price(conn, row["id"]), len(history))


def main() -> int:
    config.setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--import-approved", type=Path, metavar="FILE")
    parser.add_argument("--cost", type=int)
    parser.add_argument("--margin", type=float)
    args = parser.parse_args()
    if not args.import_approved and (args.cost is not None or args.margin is not None):
        parser.error("Provide --import-approved so the settings apply to one product.")
    try:
        with database() as conn:
            init_db(conn)
            if args.import_approved:
                import_approved(conn, args.import_approved, args.cost, args.margin)
            show_summary(conn)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as error:
        log.error("Database operation failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())







