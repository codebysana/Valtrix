"""Find listings once, show all decisions, and save only reviewed choices."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

import config
import credits
from tools import cache
from tools.matching import Product, listing_id, mismatch, words
from tools.pages import site_of
from tools.scraper import scrape_product
from tools.search import search

log = logging.getLogger("finder")


def product_link(url: str) -> bool:
    try:
        parts = urlparse(url)
        site = site_of(url)
        if parts.scheme != "https" or parts.netloc not in (site, "www." + site):
            return False
        prefix = "/item/" if site == "olx.com.pk" else "/products/"
        return site in config.SEARCH_DOMAINS and parts.path.startswith(prefix) and bool(parts.path[len(prefix):])
    except ValueError:
        return False


def daraz_details(url: str) -> dict[str, str]:
    """Daraz can omit the brand from its title. Reuse the same Olostep response."""
    page = cache.get("page:" + url) or {}
    markdown = page.get("md", "")
    details = {}
    for field, label in (("brand", "Brand:"), ("seller", "Sold by")):
        match = re.search(rf"^{label}\s*\[([^\]\n]+)\]", markdown, re.M | re.I)
        if match:
            details[field] = match.group(1).strip()
    return details


def verify(product: Product, row: dict) -> None:
    try:
        listing = scrape_product(row["url"])
    except Exception as exc:
        row["reason"] = f"scrape failed ({type(exc).__name__})"
        return
    if not listing:
        row["reason"] = "no verifiable price"
        return
    row.update(asdict(listing))
    if listing.site == "daraz.pk":
        row.update(daraz_details(listing.url))
    brand = row.get("brand", "")
    reason = mismatch(product, (listing.title or "") + " " + brand)
    if brand and product.brand and words(brand) != words(product.brand):
        reason = "different brand in listing details"
    low, high = (round(product.price_pkr * ratio) for ratio in config.PRICE_RANGE)
    if reason:
        row["reason"] = "product page: " + reason
    elif listing.in_stock is False:
        row["reason"] = "out of stock"
    elif not low <= listing.price_pkr <= high:
        row["reason"] = f"outside Rs {low:,}-{high:,}"
    else:
        row["keep"] = True
        row["reason"] = f"title matches and price within Rs {low:,}-{high:,}"
        if brand:
            row["reason"] += f", brand: {brand}"
        if row.get("seller"):
            row["reason"] += ", seller: " + row["seller"]
        if listing.in_stock is None:
            row["reason"] += ", stock unknown"
        if listing.site == "olx.com.pk":
            row["reason"] += ", check condition and rounded price"


def evaluate(product: Product, links: list[dict]) -> list[dict]:
    seen = {listing_id(product.url)}
    checks = 0
    decisions = []
    for link in links:
        url, title = link.get("url") or "", link.get("title") or ""
        row = {"url": url, "title": title, "keep": False}
        decisions.append(row)
        if not product_link(url):
            row["reason"] = "not a supported product link"
            continue
        identity = listing_id(url)
        if identity in seen:
            row["reason"] = "seller's own listing" if identity == listing_id(product.url) else "duplicate listing"
            continue
        seen.add(identity)
        reason = mismatch(product, title)
        if reason == "brand not confirmed" and site_of(url) == "daraz.pk":
            # The brand field is often available only on the product page.
            reason = mismatch(product, title + " " + product.brand)
        if reason:
            row["reason"] = reason
        elif checks >= config.MAX_COMPETITORS:
            row["reason"] = "not checked: development limit"
        else:
            checks += 1
            verify(product, row)
    return decisions


def review_file(url: str, status: str) -> Path:
    # Keep separate reviews for different seller variants but ignore tracking tags.
    key = hashlib.sha256(url.split("?")[0].split("#")[0].encode()).hexdigest()[:16]
    return config.REVIEW_DIR / f"{key}.{status}.json"


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def load_approved(url: str) -> list[dict] | None:
    path = review_file(url, "approved")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["listings"]
    return None


def discover(product: Product, refresh: bool = False) -> list[dict] | None:
    if not refresh:
        approved = load_approved(product.url)
        if approved is not None:
            log.info("Using the approved list. Prices are from the review date.")
            return approved
    path = review_file(product.url, "pending")
    if not refresh and path.exists():
        review = json.loads(path.read_text(encoding="utf-8"))
        if review["product"] == asdict(product):
            log.info("Reopening saved review without another search.")
            return review["listings"]
    links = search(product.query())
    if links is None:
        return None
    rows = evaluate(product, links)
    save(path, {"product": asdict(product), "listings": rows})
    return rows


def approve(url: str, numbers: list[int]) -> list[dict]:
    path = review_file(url, "pending")
    if not path.exists():
        raise ValueError("No pending review for this product.")
    review = json.loads(path.read_text(encoding="utf-8"))
    rows = review["listings"]
    if not numbers or any(i < 1 or i > len(rows) or not rows[i-1]["keep"] for i in numbers):
        raise ValueError("Choose only KEEP row numbers from the pending review.")
    review["listings"] = [rows[i-1] for i in dict.fromkeys(numbers)]
    save(review_file(url, "approved"), review)
    path.replace(review_file(url, "reviewed"))
    return review["listings"]


def main() -> int:
    config.setup_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--title")
    parser.add_argument("--price", type=int)
    parser.add_argument("--brand", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--condition", choices=("new", "used"), default="new")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--approve", type=int, nargs="+")
    actions.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    try:
        if args.approve:
            rows = approve(args.url, args.approve)
            log.info("Saved %d approved listings.", len(rows))
        elif not args.refresh and load_approved(args.url) is not None:
            rows = load_approved(args.url)
            log.info("Approved listings from disk. Prices are snapshots.")
        else:
            if not args.title or not args.price or args.price <= 0:
                raise ValueError("Supply --title and a positive --price in PKR.")
            product = Product(args.url, args.title, args.price, args.brand, args.model, args.condition)
            rows = discover(product, args.refresh)
        if rows is None:
            return 1
        for i, row in enumerate(rows, 1):
            log.info("%d %s | %s | Rs %s | %s | %s", i, "KEEP" if row["keep"] else "SKIP",
                     row["title"], row.get("price_pkr", "?"), row["reason"], row["url"].split("?")[0])
        if not any(row["keep"] for row in rows):
            log.info("No verified matches for approval.")
        return 0
    except (ValueError, OSError) as error:
        log.error("%s", error)
        return 1
    finally:
        log.info(credits.run_summary())


if __name__ == "__main__":
    raise SystemExit(main())


