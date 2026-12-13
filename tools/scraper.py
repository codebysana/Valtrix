"""Phase 1: scrape one product page with Olostep and pull out title, price and stock.

How it works, in short:
  1. Olostep fetches the page and returns the HTML (it does the heavy lifting:
     browser, JavaScript, blocking).
  2. A small per-site function finds the price in that HTML. Daraz, OLX and
     Zellbury each hide it somewhere different (see the extractors below).
  3. price_parser turns the text into a whole number, or None if unsure.

Run it by hand:  python -m tools.scraper URL [URL ...] [--force]
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import logging
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


import config  # keep this import first: it loads .env before the SDK is imported
import credits
from tools.pages import fetch, site_of

from tools.price_parser import parse_price

log = logging.getLogger(__name__)


@dataclass
class ScrapeResult:
    url: str
    site: str
    title: str | None
    price_pkr: int
    currency: str
    # None means "the page doesn't tell us". It is not the same as out of stock.
    in_stock: bool | None
    scraped_at: str


@dataclass
class Extracted:
    """What an extractor found on the page, before we trust it."""
    title: str | None
    price_text: str | None
    in_stock: bool | None
    currency: str = "PKR"


# --- Small HTML helpers -------------------------------------------------------
# Match product-specific fields because pages also contain unrelated prices.

def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    text = re.sub(r"\s+", " ", html_lib.unescape(text)).strip()
    return text or None


def _meta(page: str, prop: str) -> str | None:
    """Value of <meta property="prop" content="..."> (attribute order can vary)."""
    p = re.escape(prop)
    for pattern in (
        rf'<meta[^>]*(?:property|name)=["\']{p}["\'][^>]*content=["\']([^"\']*)["\']',
        rf'<meta[^>]*content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{p}["\']',
    ):
        match = re.search(pattern, page, re.IGNORECASE)
        if match:
            return _clean(match.group(1))
    return None


def _json_ld_product(page: str) -> dict[str, Any] | None:
    """The schema.org Product block from <script type="application/ld+json">."""
    for raw in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.DOTALL | re.IGNORECASE):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        blocks = data.get("@graph", [data]) if isinstance(data, dict) else data
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = block.get("@type")
            if kind == "Product" or (isinstance(kind, list) and "Product" in kind):
                return block
    return None


def _first_offer(product: dict[str, Any] | None) -> dict[str, Any]:
    offers = (product or {}).get("offers")
    if isinstance(offers, list):
        offers = offers[0] if len(offers) == 1 else None
    return offers if isinstance(offers, dict) else {}


def _availability(value: str | None) -> bool | None:
    if not isinstance(value, str):
        return None
    status = re.sub(r"[\s_-]", "", value.rstrip("/").split("/")[-1].lower())
    if status in {"outofstock", "soldout", "discontinued"}:
        return False
    if status in {"instock", "available"}:
        return True
    return None


def _stock(page: str, offer: dict[str, Any]) -> bool | None:
    evidence = {
        _availability(offer.get("availability")),
        _availability(_meta(page, "product:availability")),
        _availability(_meta(page, "og:availability")),
    }
    # A disabled button can also mean that a size has not been selected.
    if False in evidence:
        return False
    return True if True in evidence else None


def _title(page: str) -> str | None:
    """Best title we can find: JSON-LD name, then og:title, then <h1>, then <title>."""
    product = _json_ld_product(page)
    if product and product.get("name"):
        return _clean(str(product["name"]))
    if (og := _meta(page, "og:title")):
        return re.sub(r"\s*\|\s*Daraz\.pk$", "", og)
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.DOTALL | re.IGNORECASE)
    if h1:
        return _clean(re.sub(r"<[^>]+>", "", h1.group(1)))
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.DOTALL | re.IGNORECASE)
    return _clean(title.group(1)) if title else None


# --- Per-site extractors ------------------------------------------------------

def _extract_daraz(page: str) -> Extracted:
    # The deleted price and the analytics value can both be the original price.
    current = re.search(
        r"""<span\b[^>]*class=["'][^"']*\bpdp-price_type_normal\b[^"']*["'][^>]*>\s*([^<]+)""",
        page, re.I,
    )
    found = _extract_generic(page)
    if current:
        found.price_text = _clean(current.group(1))
    elif not found.price_text and "pdp-price_type_deleted" not in page:
        embedded = re.search(r'"pdt_price"\s*:\s*"([^"]+)"', page)
        if embedded:
            found.price_text = _clean(embedded.group(1))
    if found.in_stock is None and re.search(
        r'<button\b(?![^>]*\bdisabled\b)[^>]*\badd-to-cart-buy-now-btn\b[^>]*>'
        r'(?:\s*<span[^>]*>)*\s*Add to Cart\s*</span>', page, re.I
    ):
        found.in_stock = True
    return found


def _extract_olx(page: str) -> Extracted:
    # Related ads reuse the Price label, even when the main listing has expired.
    main = re.split(r"""aria-label=["']Related Ads["']""", page, maxsplit=1, flags=re.I)[0]
    found = _extract_generic(main)
    match = re.search(r"""aria-label=["']Price["'][^>]*>(?:\s*<[^>]+>)*\s*([^<]+)""", main, re.I)
    if not match:
        return found
    display = _clean(match.group(1))
    if display and re.search(r"\b(?:lacs?|lakhs?|crores?)\b", display, re.I):
        # Prefer precise listing metadata. Free-text descriptions can mention other amounts.
        if found.price_text and parse_price(found.price_text):
            return found
        log.warning("OLX displays %s. The amount in rupees is approximate.", display)
    found.price_text = display
    return found


def _extract_generic(page: str) -> Extracted:
    # Works for sites that follow common conventions. Zellbury (a Shopify store)
    # has <meta property="og:price:amount" content="3,890">. Other stores put the
    # price in the JSON-LD Product block instead.
    offer = _first_offer(_json_ld_product(page))
    price_text = (
        _meta(page, "og:price:amount")
        or _meta(page, "product:price:amount")
        or (str(offer["price"]) if offer.get("price") is not None else None)
    )
    currency = (
        _meta(page, "og:price:currency")
        or _meta(page, "product:price:currency")
        or offer.get("priceCurrency")
        or "PKR"
    )
    return Extracted(
        title=_title(page),
        price_text=price_text,
        in_stock=_stock(page, offer),
        currency=str(currency).upper(),
    )


def extract_product(site: str, page: str) -> Extracted:
    if site == "samsung.com":
        # Match the selected storage and its full purchase price, never a financing offer.
        text = _clean(re.sub(r"<[^>]*>", " ", page)) or ""
        offers = set(re.findall(
            r"Buy\s+Galaxy S26 Ultra\s+256\s*GB\s+for\s+Rs\.?\s*([\d,]+)(?:\.00)?(?=\s+or\b)",
            text, re.I))
        return Extracted("Samsung Galaxy S26 Ultra · 256 GB",
                         offers.pop() if len(offers) == 1 else None, None)
    if site == "daraz.pk":
        return _extract_daraz(page)
    if site == "olx.com.pk":
        return _extract_olx(page)
    return _extract_generic(page)


def _save_debug_page(site: str, page: str) -> Path:
    """Keep the page that had no price, so we can open it and see why."""
    config.DEBUG_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%H%M%S")
    path = config.DEBUG_DIR / f"{site.replace('.', '_')}_{stamp}.html"
    path.write_text(page, encoding="utf-8")
    return path


def scrape_product(url: str, force: bool = False) -> ScrapeResult | None:
    """Scrape one product URL. Returns None (and logs why) if we can't trust the result."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            raise ValueError
    except ValueError:
        log.error("Expected a public HTTP or HTTPS product URL.")
        return None

    return parse_response(url, fetch(url, force=force))


def parse_response(url: str, response: dict | None) -> ScrapeResult | None:
    """Use the same extraction rules for individual and batch pages."""
    site = site_of(url)
    if not response:
        return None
    page = response.get("html")
    if not page:
        log.error("%s returned no HTML for price extraction.", site)
        return None

    found = extract_product(site, page)
    if site == "kkmart.pk" and found.in_stock is None and found.title:
        if re.search(r"(?im)^In stock\s+" + re.escape(found.title), response.get("md", "")):
            found.in_stock = True
    if found.currency != "PKR":
        log.error("%s: price is in %s, we only handle PKR. Skipping.", url, found.currency)
        return None
    if found.price_text is None:
        saved = _save_debug_page(site, page)
        log.error("%s: no reliable price field. HTML saved to %s", site, saved)
        return None

    price = parse_price(found.price_text)
    if price is None:
        log.error("%s: found price text %r but could not read it as a number.", url, found.price_text)
        return None

    return ScrapeResult(
        url=url,
        site=site,
        title=found.title,
        price_pkr=price,
        currency="PKR",
        in_stock=found.in_stock,
        scraped_at=response["scraped_at"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape product pages and print the clean result")
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--force", action="store_true", help="Ignore the 10-minute cache (costs credits)")
    args = parser.parse_args()

    config.setup_logging()
    for url in dict.fromkeys(args.urls):
        try:
            result = scrape_product(url, force=args.force)
            if result:
                log.info("%s", json.dumps(asdict(result), ensure_ascii=False, indent=2))
        except Exception as error:
            log.error("Skipping page after %s", type(error).__name__)
    log.info(credits.run_summary())


if __name__ == "__main__":
    main()


