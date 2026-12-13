"""Compare saved or live Olostep results without guessing a selling price."""
from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from urllib.parse import urlparse

import config
import credits
from tools.pages import fetch, site_of
from tools.scraper import extract_product

log = logging.getLogger("spike")
PRICE_HINT = re.compile(
    r"(?<![a-z])(?:Rs\.?|PKR|₨)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:lac|lakh|crore)s?)?|\d[\d,]*/-",
    re.I,
)


def logged_urls() -> list[str]:
    # Snapshot the log before writing new calls, so a run can't grow its own input.
    with config.CREDIT_LOG_FILE.open(encoding="utf-8", newline="") as file:
        urls = [row["target"] for row in csv.DictReader(file)
                if row["call"] == "scrape" and row["ok"] == "True"]
    return list(dict.fromkeys(reversed(urls)))[:3][::-1]


def inspect_page(url: str, page: dict) -> None:
    html, markdown = page["html"], page["md"]
    hints = list(dict.fromkeys(PRICE_HINT.findall(markdown)))[:5]
    log.info("%s | wait %d ms | Markdown %d chars %s | HTML %d chars",
             site_of(url), page["wait"], len(markdown), hints, len(html))
    found = extract_product(site_of(url), html)
    log.info("Title: %s | HTML price candidate: %s | stock: %s",
             found.title, found.price_text, found.in_stock)
    if page.get("json"):
        log.info("LLM output (unverified): %s", page["json"])


def run_one(index: int, url: str, args: argparse.Namespace) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username:
        log.error("Invalid product URL at position %d", index)
        return False
    page = fetch(url, force=args.force, wait=args.wait, llm=args.llm)
    if not page:
        return False
    inspect_page(url, page)
    folder = config.SPIKE_DIR / "latest"
    folder.mkdir(parents=True, exist_ok=True)
    for suffix in ("html", "md", "json"):
        content = page.get(suffix)
        if content:
            if not isinstance(content, str):
                content = json.dumps(content, ensure_ascii=False, indent=2)
            (folder / f"{index}_{site_of(url)}.{suffix}").write_text(content, encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="*")
    parser.add_argument("--from-log", action="store_true", help="Last 3 distinct successful scrape URLs")
    parser.add_argument("--llm", action="store_true", help="Include structured JSON (~10 credits per URL)")
    parser.add_argument("--wait", type=int, help="Override site wait in milliseconds")
    parser.add_argument("--force", action="store_true", help="Bypass ten-minute cache")
    args = parser.parse_args()
    config.setup_logging()
    if bool(args.urls) == args.from_log:
        parser.error("Provide URLs or --from-log")
    if args.wait is not None and args.wait < 0:
        parser.error("--wait must be non-negative")
    if args.from_log and not config.CREDIT_LOG_FILE.exists():
        parser.error("No credit log yet. Provide product URLs.")
    urls = logged_urls() if args.from_log else args.urls
    if not urls:
        parser.error("No successful scrapes in the log")
    failed = 0
    for index, url in enumerate(dict.fromkeys(urls), 1):
        try:
            if not run_one(index, url, args):
                failed += 1
        except Exception as error:
            log.error("Page %d failed (%s). Continuing.", index, type(error).__name__)
            failed += 1
    log.info(credits.run_summary())
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
