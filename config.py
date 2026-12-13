"""Settings and secrets in one place. Every other module imports from here."""
from __future__ import annotations

import logging
import os
import warnings
import sys
from pathlib import Path

from dotenv import load_dotenv

if sys.platform == "win32":
    # Use the same trusted certificate authorities as Windows, including local ones.
    import truststore

    truststore.inject_into_ssl()

# This has to run before anything imports `olostep`: the SDK reads
# OLOSTEP_API_TIMEOUT once, at import time, so a late load_dotenv() is ignored.
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
os.environ.setdefault("OLOSTEP_API_TIMEOUT", "60")
MAX_COMPETITORS = 5
DROP_THRESHOLD_PCT = 3
BATCH_MIN_URLS = 5
BATCH_SIZE = 100
SEARCH_LIMIT = 12
SEARCH_DOMAINS = ("daraz.pk", "olx.com.pk", "zellbury.com")
PRICE_RANGE = (0.5, 1.5)
DB_FILE = BASE_DIR / "price_monitor.db"
REVIEW_DIR = BASE_DIR / "competitor_lists"
SPIKE_DIR = BASE_DIR / "spike_output"

# --- Olostep -----------------------------------------------------------------
# The SDK reads OLOSTEP_API_KEY from the environment itself. We never print it.
# The SDK counts attempts, not retries (its log said "attempt 1/2" with
# max_retries=2), so 3 attempts = the first try plus 2 retries.
OLOSTEP_ATTEMPTS = 3

# Some sites draw the price with JavaScript after the page loads. For those we
# ask Olostep to wait before grabbing the page (milliseconds). Daraz needed it
# in the spike test. OLX failed twice without it and worked with it; one run is
# not proof, so treat OLX's 5000 as a guess until we see more runs.
SITE_WAIT_MS: dict[str, int] = {
    "samsung.com": 6000,
    "daraz.pk": 5000,
    "olx.com.pk": 5000,
}

# Estimated credits per call, from the Olostep docs. A failed scrape cost 0 in
# our spike. Real cost can differ, so always compare with the dashboard balance.
CREDIT_COSTS: dict[str, int] = {"scrape": 1, "llm_extract": 10, "search": 15}

# --- Caching -----------------------------------------------------------------
# Never scrape the same URL twice inside this window unless forced.
CACHE_TTL_SECONDS = 10 * 60
CACHE_FILE = BASE_DIR / ".cache" / "scrape_cache.json"

# One line per Olostep call, so the credit budget survives between runs.
CREDIT_LOG_FILE = BASE_DIR / "credit_log.csv"
CREDIT_BUDGET = 5000

# When a page comes back without a price, we save it here so we can open it and
# see what Olostep actually returned instead of guessing.
DEBUG_DIR = BASE_DIR / ".debug"


def setup_logging(level: int = logging.INFO) -> None:
    """Plain, readable logs. Quiet the chatty libraries so ours stand out."""
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    # "olostep" is set to ERROR (not WARNING) because its extra-fields notice is
    # a WARNING that would print on every call.
    for noisy, noisy_level in (("httpx", logging.WARNING), ("httpcore", logging.WARNING), ("olostep", logging.ERROR)):
        logging.getLogger(noisy).setLevel(noisy_level)
    # Our SDK (1.2.3) warns that the API sends fields it doesn't know yet
    # (cost_usd, from_cache). It is harmless, but it prints on every call.
    warnings.filterwarnings("ignore", message="The API response from .* extra field")





# Claude only explains a price after the local rules have selected it.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
ANTHROPIC_TIMEOUT = 15.0

# External delivery is opt-in. Without credentials the SQLite dashboard still works.
TELEGRAM_ENABLED = os.getenv("TELEGRAM_ENABLED", "").strip().lower() == "true"
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
SMTP_ENABLED = os.getenv("SMTP_ENABLED", "").lower() == "true"
SMTP_PORT = 587
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip()
SMTP_TO = os.getenv("SMTP_TO", "").strip()
NOTIFY_TIMEOUT = 15

# Local schedule. ZoneInfo reads tzdata on Windows.
MONITOR_TIME = os.getenv("MONITOR_TIME", "09:00")
MONITOR_ZONE = "Asia/Karachi"
MONITOR_LOCK = BASE_DIR / ".monitor.lock"
MONITOR_LOG = BASE_DIR / "monitor.log"


