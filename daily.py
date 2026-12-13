"""Local daily scheduling and a cross-process lock for manual and scheduled checks."""
from __future__ import annotations

import logging
import os
import re
from contextlib import contextmanager
from datetime import datetime
from logging.handlers import RotatingFileHandler
from typing import Callable, Iterator
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

import config

log = logging.getLogger("schedule")


def daily_trigger(clock: str) -> CronTrigger:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock):
        raise ValueError("MONITOR_TIME must use HH:MM, for example 09:00.")
    hour, minute = map(int, clock.split(":"))
    return CronTrigger(hour=hour, minute=minute, second=0, timezone=ZoneInfo(config.MONITOR_ZONE))


def next_check(trigger: CronTrigger) -> datetime:
    now = datetime.now(trigger.timezone)
    return trigger.get_next_fire_time(None, now)


@contextmanager
def monitor_lock() -> Iterator[bool]:
    """The OS releases this lock when a process exits, including after a crash."""
    with config.MONITOR_LOCK.open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            yield False
            return
        yield True


def enable_log() -> None:
    handler = RotatingFileHandler(config.MONITOR_LOG, maxBytes=1_000_000,
                                  backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)


def build_scheduler(trigger: CronTrigger, check: Callable[[], int]) -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone=trigger.timezone)

    def run_job() -> None:
        if check() != 0:
            log.error("Daily check had errors. The next daily run remains scheduled.")

    scheduler.add_job(run_job, trigger=trigger, id="daily_price_monitor",
                      max_instances=1, coalesce=True, misfire_grace_time=3600)
    return scheduler


def serve(trigger: CronTrigger, check: Callable[[], int]) -> None:
    scheduler = build_scheduler(trigger, check)
    log.info("Daily monitor running. Next check %s. Press Ctrl+C to stop.", next_check(trigger))
    try:
        scheduler.start()
    except KeyboardInterrupt:
        log.info("Stopping daily checks.")
    finally:
        if scheduler.running:
            scheduler.shutdown()
