"""Synthetic demo data. This module never opens the live database or the network."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import db
from tools.scraper import ScrapeResult

# Each series has 14 daily samples. The next check supplies one more observation.
SERIES = [
    ("Glow Studio", "daraz.pk", [330, 328, 320, 322, 310, 312, 306, 308, 300, 295, 305, 306, 312, 315]),
    ("Lahore Beauty", "olx.com.pk", [310, 308, 302, 297, 303, 295, 290, 294, 288, 295, 291, 288, 286, 289]),
    ("Brush House", "daraz.pk", [355, 346, 349, 340, 342, 330, 337, 335, 345, 340, 331, 325, 332, 327]),
]


def seed(conn: sqlite3.Connection) -> None:
    pid = db.add_product(conn, "https://example.org/demo", "13-Piece Makeup Brush Set", 280, 200, 20)
    add_series(conn, pid, 280)


def add_series(conn: sqlite3.Connection, pid: int, selling: int) -> None:
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=13, minutes=30)
    for index, (seller, site, prices) in enumerate(SERIES):
        url = f"https://example.org/demo/{pid}/{index}"
        cid = db.add_competitor(conn, pid, url, site, seller)
        for day, sample in enumerate(prices):
            price = max(1, round(sample * selling / 280))
            db.save_price(conn, cid, price, True, (start + timedelta(days=day)).isoformat())


def observations(conn: sqlite3.Connection, pid: int) -> dict[str, ScrapeResult]:
    """Repeat the same snapshot on a second click to demonstrate duplicate protection."""
    results = {}
    for row in db.get_competitors(conn, pid):
        history = db.get_price_history(conn, row["id"])
        previous = history[13]
        stamp = datetime.fromisoformat(previous["scraped_at"]) + timedelta(minutes=30)
        price = previous["price_pkr"]
        if row["seller"] == SERIES[0][0]:
            price = max(1, round(price * 269 / 315))
        results[row["url"]] = ScrapeResult(row["url"], row["site"], row["seller"], price,
                                           "PKR", True, stamp.isoformat())
    return results
