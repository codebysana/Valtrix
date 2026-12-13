"""Keeps count of Olostep credits so the 5,000 budget never surprises us.

Every Olostep call goes through record(). The numbers are estimates from the
docs; the dashboard balance is the truth.
"""
from __future__ import annotations

import csv
import logging
from datetime import datetime, timezone

import config

log = logging.getLogger(__name__)

# What happened during this run only: (call, estimated credits, ok)
_this_run: list[tuple[str, int, bool]] = []


def start_run() -> None:
    """Reset the per-run summary without changing the lifetime CSV."""
    _this_run.clear()


def record(call: str, target: str, credits: int, ok: bool = True) -> None:
    """Log one Olostep call, in memory and in credit_log.csv."""
    _this_run.append((call, credits, ok))
    log.info("Olostep %s: ~%d credit(s), %s, %s", call, credits, "ok" if ok else "FAILED", target)

    is_new_file = not config.CREDIT_LOG_FILE.exists()
    with config.CREDIT_LOG_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if is_new_file:
            writer.writerow(["time_utc", "call", "target", "est_credits", "ok"])
        writer.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"), call, target, credits, ok])


def lifetime_total() -> int:
    """Sum of every estimated credit ever logged on this machine."""
    if not config.CREDIT_LOG_FILE.exists():
        return 0
    with config.CREDIT_LOG_FILE.open(newline="", encoding="utf-8") as f:
        return sum(int(row["est_credits"]) for row in csv.DictReader(f))


def run_summary() -> str:
    """One short paragraph to print at the end of a run."""
    spent = sum(credits for _, credits, _ in _this_run)
    failed = sum(1 for _, _, ok in _this_run if not ok)
    total = lifetime_total()
    return (
        f"Credits this run (estimated): {spent} across {len(_this_run)} call(s), {failed} failed. "
        f"Logged so far: {total} of {config.CREDIT_BUDGET}."
    )

