"""Bulk retrieval for the monitor. Never re-fetch a failed batch item individually."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

import config
import credits
from olostep import Olostep, RetryStrategy
from tools import cache
from tools.scraper import ScrapeResult, parse_response, scrape_product

log = logging.getLogger(__name__)


def batch_pages(urls: list[str]) -> dict[str, dict]:
    cost = len(urls) * config.CREDIT_COSTS["scrape"]
    if credits.lifetime_total() + cost > config.CREDIT_BUDGET:
        log.error("Batch exceeds the remaining credit budget.")
        return {}
    if not os.getenv("OLOSTEP_API_KEY"):
        log.error("Missing OLOSTEP_API_KEY.")
        return {}

    targets = {f"item-{i}": url for i, url in enumerate(urls)}
    jobs = [{"custom_id": key, "url": url} for key, url in targets.items()]
    try:
        client = Olostep(retry_strategy=RetryStrategy(max_retries=config.OLOSTEP_ATTEMPTS))
        batch = client.batches.create(urls=jobs)
    except Exception as error:
        credits.record("batch.create", f"{len(urls)} URLs", 0, ok=False)
        log.error("Batch creation failed (%s).", type(error).__name__)
        for url in urls:
            cache.put("page:" + url, {}, invalidate=url)
        return {}

    credits.record("batch.create", batch.id, cost)
    pages = {}
    try:
        # The SDK waits for completion and paginates. Results can arrive out of order.
        for item in batch.items():
            url = targets.get(item.custom_id)
            if not url or url in pages:
                log.warning("Skipping unexpected or repeated batch item.")
                continue
            try:
                content = item.retrieve(["html", "markdown"])
                html = content.html_content
                if not html:
                    raise ValueError("Empty HTML")
                pages[url] = {
                    "html": html, "md": content.markdown_content or "", "wait": 0,
                    "scraped_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
                credits.record("batch.retrieve", url, 0)
            except Exception as error:
                credits.record("batch.retrieve", url, 0, ok=False)
                log.warning("Batch item unavailable (%s).", type(error).__name__)
        credits.record("batch.items", batch.id, 0)
    except Exception as error:
        credits.record("batch.items", batch.id, 0, ok=False)
        log.error("Batch iteration stopped (%s). Keeping completed items.", type(error).__name__)

    for url in urls:
        cache.put("page:" + url, pages.get(url, {}), invalidate=url)
    return pages


def collect(urls: list[str]) -> dict[str, ScrapeResult | None]:
    """Use each URL once, including when two products share a competitor."""
    results = {}
    pending = []
    for url in dict.fromkeys(urls):
        saved = cache.get("page:" + url)
        if saved is None:
            pending.append(url)
        else:
            results[url] = read_one(url, saved)

    for start in range(0, len(pending), config.BATCH_SIZE):
        group = pending[start:start + config.BATCH_SIZE]
        if len(group) < config.BATCH_MIN_URLS:
            for url in group:
                results[url] = read_one(url)
        else:
            pages = batch_pages(group)
            for url in group:
                results[url] = read_one(url, pages.get(url, {}))
    return results


def read_one(url: str, page: dict | None = None) -> ScrapeResult | None:
    try:
        if page is None:
            return scrape_product(url)
        return parse_response(url, page)
    except Exception as error:
        log.warning("Cannot read %s (%s).", url, type(error).__name__)
        return None
