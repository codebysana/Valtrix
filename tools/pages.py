"""One Olostep request per URL, shared by the spike and the product scraper."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import config
import credits
from olostep import LLMExtract, Olostep, RetryStrategy
from tools import cache

log = logging.getLogger(__name__)
SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "price": {"type": "string"},
        "currency": {"type": "string"},
        "in_stock": {"type": "boolean"},
    },
}


def site_of(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


def fetch(url: str, *, force: bool = False, wait: int | None = None,
          llm: bool = False) -> dict | None:
    key = "page:" + url
    if not force:
        saved = cache.get(key)
        if saved is not None:
            if not saved:
                log.warning("Previous request failed. Wait ten minutes or use --force.")
            elif llm and not saved.get("json"):
                log.warning("Cached page has no LLM result. Use --force to request it.")
            return saved or None
        if cache.get(url):
            log.warning("Only a recent price is cached. Wait ten minutes or use --force.")
            return None

    call = "llm_extract" if llm else "scrape"
    cost = config.CREDIT_COSTS[call]
    if credits.lifetime_total() + cost > config.CREDIT_BUDGET:
        log.error("Estimated credit budget exhausted. Skipping %s", site_of(url))
        return None
    if not os.getenv("OLOSTEP_API_KEY"):
        log.error("Set OLOSTEP_API_KEY in .env before a live run.")
        return None

    if wait is None:
        wait = config.SITE_WAIT_MS.get(site_of(url), 0)
    formats = ["markdown", "html"]
    options = {}
    if llm:
        formats.append("json")
        options["llm_extract"] = LLMExtract(schema=SCHEMA)

    try:
        client = Olostep(retry_strategy=RetryStrategy(max_retries=config.OLOSTEP_ATTEMPTS))
        result = client.scrapes.create(
            url_to_scrape=url, formats=formats, wait_before_scraping=wait, **options
        )
    except Exception as error:
        # SDK errors may contain request details. Keep credentials out of logs.
        log.error("Olostep failed for %s (%s)", site_of(url), type(error).__name__)
        credits.record(call, url, 0, ok=False)
        cache.put(key, {}, invalidate=url)
        return None

    page = {"scraped_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "html": result.html_content or "", "md": result.markdown_content or "",
            "json": result.json_content if llm else None, "wait": wait}
    ok = bool(page["html"] or page["md"] or page["json"])
    credits.record(call, url, cost, ok=ok)
    cache.put(key, page if ok else {}, invalidate=url)
    if not ok:
        log.error("Olostep returned no content for %s", site_of(url))
        return None
    return page

