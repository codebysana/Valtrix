"""Compare approved listings with SQLite history and flag credible drops locally."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import logging
import sqlite3
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation

import config
import credits
import daily
import db
import pricing
import notifier
from tools.batch import collect
from tools.scraper import ScrapeResult

log = logging.getLogger("monitor")


@dataclass(frozen=True)
class Check:
    competitor_id: int
    seller: str
    previous: int | None
    current: int | None
    status: str
    drop_pct: Decimal | None = None
    recommendation: pricing.Recommendation | None = None


def threshold_pct(value: str | float | Decimal) -> Decimal:
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Enter a numeric drop threshold.") from None
    if not number.is_finite() or not 0 < number <= 100:
        raise ValueError("Drop threshold must be above 0 and at most 100%.")
    return number


def compare(conn: sqlite3.Connection, listing: sqlite3.Row,
            result: ScrapeResult | None, threshold: Decimal) -> Check:
    cid = listing["id"]
    seller = listing["seller"] or listing["url"]
    last = db.last_observation(conn, cid)
    old = last["price_pkr"] if last else None
    new = result.price_pkr if result else None

    def skip(reason: str) -> Check:
        return Check(cid, seller, old, new, "skipped: " + reason)

    if result is None:
        return skip("scrape failed or price missing")
    if result.url != listing["url"] or result.currency != "PKR":
        return skip("wrong listing or currency")
    if type(new) is not int or new <= 0:
        return skip("invalid price")
    if result.in_stock is False:
        return skip("out of stock")
    if last:
        timestamp = db.utc_timestamp(result.scraped_at)
        if timestamp == last["scraped_at"] and new == old:
            return skip("already recorded")
        if timestamp <= last["scraped_at"]:
            return skip("stale or conflicting observation")

    drop = None
    status = "baseline"
    if old is not None:
        # Compare exact rupee differences before rounding percentages for display.
        delta = (old - new) * 100
        if abs(delta) > 60 * old:
            return skip("change exceeds 60%")
        drop = Decimal(delta) / old
        status = "DROP" if delta >= threshold * old else "saved"

    if not db.save_price(conn, cid, new, result.in_stock, result.scraped_at):
        return skip("already recorded")
    return Check(cid, seller, old, new, status, drop)


def recommend_for_product(product: sqlite3.Row, checks: list[Check],
                          observed: dict[int, ScrapeResult | None], *, offline: bool = False) -> list[Check]:
    """Decide once per product after all of its competitors have been checked."""
    if not any(check.status == "DROP" for check in checks):
        return checks
    if product["cost_price"] is None or product["min_margin_pct"] is None:
        log.info("%s | drop recorded, pricing needs cost and margin.", product["title"])
        return checks

    prices = []
    for check in checks:
        result = observed.get(check.competitor_id)
        if check.status in {"saved", "baseline", "DROP", "skipped: already recorded"}:
            if result and result.in_stock is True:
                prices.append(result.price_pkr)
    decision = pricing.suggest_price(product["price_pkr"], product["cost_price"],
                                     product["min_margin_pct"], prices)
    if decision is None:
        log.info("%s | no verified in-stock prices for a recommendation.", product["title"])
        return checks
    recommendation = (pricing.Recommendation(decision, pricing.template(decision), "template")
                      if offline else pricing.explain(decision))
    log.info("%s | suggested Rs %d | %s | %s", product["title"], decision.suggested,
             recommendation.source, recommendation.explanation)
    return [replace(check, recommendation=recommendation) if check.status == "DROP" else check
            for check in checks]


def record_alerts(conn: sqlite3.Connection, checks: list[Check],
                  products: list[sqlite3.Row], rows: list[sqlite3.Row], *, offline: bool = False) -> None:
    """Commit the dashboard records first so a restart cannot send them again."""
    listings = {row["id"]: row for row in rows}
    sellers = {product["id"]: product for product in products}
    dashboard = notifier.Dashboard(conn)
    pending = []
    direct = db.direct_ids(conn)
    for check in checks:
        if check.status != "DROP":
            continue
        row = listings[check.competitor_id]
        product = sellers[row["product_id"]]
        if product["id"] in direct:
            suggestion = "Not applicable"
            reason = "Tracked listing. Compare with the starting price."
        elif check.recommendation:
            decision = check.recommendation.decision
            suggestion = f"Rs. {decision.suggested:,} (margin {decision.margin_pct}%)"
            reason = check.recommendation.explanation
        elif product["cost_price"] is None or product["min_margin_pct"] is None:
            suggestion = "pending"
            reason = "Cost aur minimum margin set karein."
        else:
            suggestion = "pending"
            reason = "Stock ki tasdeeq nahi hui."
        message = notifier.Message(check.competitor_id, check.current, check.seller,
                                   product["title"], check.previous, product["price_pkr"],
                                   suggestion, reason, row["url"])
        if dashboard.send(message):
            db.link_alert(conn, check.competitor_id, dashboard.alert_id)
            pending.append((dashboard.alert_id, message))
        else:
            db.link_alert(conn, check.competitor_id, None, "Duplicate alert suppressed")
            log.info("Duplicate alert suppressed for %s at Rs %d.", check.seller, check.current)
    if not pending:
        return
    conn.commit()
    for alert_id, message in pending:
        status = "dashboard" if offline else notifier.deliver(message)
        db.set_alert_status(conn, alert_id, status)
        conn.commit()
        log.info("Alert %d | %s", alert_id, status)


def run_monitor(conn: sqlite3.Connection,
                threshold: float | Decimal | None = None, *,
                product_id: int | None = None,
                demo_results: dict[str, ScrapeResult] | None = None) -> list[Check]:
    limit = threshold_pct(db.rules(conn)["threshold"] if threshold is None else threshold)
    workspace = db.workspace(conn)
    products = [p for p in db.get_products(conn) if (product_id is None or p["id"] == product_id)
                and workspace.get(p["id"], {}).get("state", "active") == "active"]
    offline = demo_results is not None
    rows = [row for product in products for row in db.get_competitors(conn, product["id"])]
    log.info("Checking %d approved listings | drop threshold %s%%", len(rows), limit)
    results = demo_results if offline else collect([row["url"] for row in rows])
    observed = {row["id"]: results.get(row["url"]) for row in rows}
    by_product = {product["id"]: [] for product in products}
    for row in rows:
        try:
            check = compare(conn, row, results.get(row["url"]), limit)
        except (ValueError, TypeError, sqlite3.IntegrityError) as error:
            check = Check(row["id"], row["seller"] or row["url"], None, None,
                          f"skipped: invalid observation ({type(error).__name__})")
        by_product[row["product_id"]].append(check)
        change = "" if check.drop_pct is None else f" | change {-check.drop_pct:+.2f}%"
        log.info("%s | %s | Rs %s -> %s%s", check.seller, check.status,
                 check.previous, check.current, change)
    checks = []
    for product in products:
        checks.extend(recommend_for_product(product, by_product[product["id"]], observed, offline=offline))
    stamp = datetime.now(timezone.utc).isoformat()
    for check in checks:
        db.log_check(conn, stamp, check)
    record_alerts(conn, checks, products, rows, offline=offline)
    # Other price movements belong in the watch feed without triggering repricing.
    for item in checks:
        if item.status != "saved" or not item.previous or item.current == item.previous:
            continue
        listing = next(r for r in rows if r["id"] == item.competitor_id)
        product = next(p for p in products if p["id"] == listing["product_id"])
        status = "dashboard"
        if not offline and (config.TELEGRAM_ENABLED or config.SMTP_ENABLED):
            message = notifier.Message(item.competitor_id, item.current, item.seller,
                                       product["title"], item.previous, product["price_pkr"],
                                       "Not applicable", "A new price was observed.", listing["url"])
            conn.commit()
            status = notifier.deliver(message)
        db.record_change_delivery(conn, stamp, item.competitor_id, status)
    drops = sum(c.status == "DROP" for c in checks)
    skipped = sum(c.status.startswith("skipped") for c in checks)
    log.info("Saved %d | drops %d | skipped %d", len(checks) - skipped, drops, skipped)
    return checks


def run_once(threshold: Decimal | float) -> int:
    """A fresh connection and credit summary for every run, including scheduled runs."""
    try:
        with daily.monitor_lock() as acquired:
            if not acquired:
                log.warning("Another monitor check is running. Skipping this one.")
                return 0
            credits.start_run()
            try:
                with db.database() as conn:
                    db.init_db(conn)
                    checks = run_monitor(conn, threshold)
                if any(c.status == "skipped: scrape failed or price missing" for c in checks):
                    log.error("One or more listings could not be checked.")
                    return 1
                return 0
            finally:
                log.info(credits.run_summary())
    except (OSError, sqlite3.Error, ValueError) as error:
        log.error("Monitor failed (%s).", type(error).__name__)
        return 1


def main(argv: list[str] | None = None) -> int:
    config.setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="Check now and exit (default)")
    mode.add_argument("--schedule", action="store_true", help="Run the daily scheduler until stopped")
    mode.add_argument("--next-run", action="store_true", help="Preview the next time without running")
    parser.add_argument("--threshold", type=threshold_pct, default=None,
                        help="Minimum percentage decrease to flag (default 3)")
    args = parser.parse_args(argv)
    if args.schedule or args.next_run:
        try:
            with db.database() as conn:
                db.init_db(conn)
                clock = db.rules(conn)["clock"]
            trigger = daily.daily_trigger(clock)
        except ValueError as error:
            parser.error(str(error))
        if args.next_run:
            log.info("Preview only | %s | %s", config.MONITOR_ZONE, daily.next_check(trigger))
            return 0
        daily.enable_log()
        daily.serve(trigger, lambda: run_once(args.threshold))
        return 0
    return run_once(args.threshold)


if __name__ == "__main__":
    raise SystemExit(main())



