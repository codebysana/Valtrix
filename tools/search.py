"""Search only the stores whose product pages we tested in Phase 0."""
from __future__ import annotations

import logging
import os

import config
import credits
from olostep import Olostep, RetryStrategy
from tools import cache

log = logging.getLogger(__name__)


def search(query: str) -> list[dict] | None:
    domains = list(config.SEARCH_DOMAINS)
    key = f"search:{domains}:{config.SEARCH_LIMIT}:{query.casefold()}"
    cached = cache.get(key)
    if cached is not None:
        return cached["links"]

    estimate = config.CREDIT_COSTS["search"]
    if credits.lifetime_total() + estimate > config.CREDIT_BUDGET:
        log.error("Search would exceed the estimated credit budget.")
        return None
    if not os.getenv("OLOSTEP_API_KEY"):
        log.error("Set OLOSTEP_API_KEY in .env to search.")
        return None

    try:
        client = Olostep(retry_strategy=RetryStrategy(max_retries=config.OLOSTEP_ATTEMPTS))
        # Filter titles before paying for individual product scrapes.
        result = client.searches.create(query, limit=config.SEARCH_LIMIT, include_domains=domains)
    except Exception as error:
        credits.record("search", query, 0, ok=False)
        log.error("Olostep Search failed (%s). No list was changed.", type(error).__name__)
        return None
    credits.record("search", query, result.credits_consumed)
    cache.put(key, {"links": result.links})
    return result.links
