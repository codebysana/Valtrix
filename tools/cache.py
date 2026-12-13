"""A tiny 10-minute cache so we never pay twice for the same page while developing.

Keep raw responses separate from parsed prices. Failed attempts also cool down.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import config

log = logging.getLogger(__name__)


def _load() -> dict[str, Any]:
    try:
        return json.loads(config.CACHE_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError:
        # A half-written file shouldn't break a run. Start fresh.
        log.warning("Cache file was unreadable, ignoring it")
        return {}


def get(url: str) -> dict[str, Any] | None:
    """Return the cached result for this URL if it is younger than the TTL."""
    entry = _load().get(url)
    if entry is None:
        return None
    age = time.time() - entry["saved_at"]
    if age >= config.CACHE_TTL_SECONDS:
        return None
    log.info("Cache hit (%.0fs old), no credits spent: %s", age, url)
    result = entry["result"]
    if result and url.startswith("page:"):
        # Older snapshots stored the fetch time only in the cache envelope.
        timestamp = datetime.fromtimestamp(entry["saved_at"], timezone.utc)
        result.setdefault("scraped_at", timestamp.isoformat(timespec="seconds"))
    return result


def put(url: str, result: dict[str, Any], *, invalidate: str | None = None) -> None:
    config.CACHE_FILE.parent.mkdir(exist_ok=True)
    cache = _load()
    if invalidate:
        cache.pop(invalidate, None)
    cache[url] = {"saved_at": time.time(), "result": result}
    config.CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")

