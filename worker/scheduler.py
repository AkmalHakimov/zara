"""
Background scheduler for Zara.

Jobs:
  - Every 30 min:  index recent vault notes
  - Every 6 hours: update writing-style profile
  - Every 24 hours: update all profile sections

Run with:
    python -m worker.scheduler
"""
from __future__ import annotations
import logging
import time

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.interval import IntervalTrigger

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [worker] %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)

scheduler = BlockingScheduler(timezone="UTC")


def job_index_recent() -> None:
    try:
        from zara.core.pipeline import get_pipeline
        pipeline = get_pipeline()
        pipeline._ensure_retrieval()
        pipeline._index_recent(limit=50)
        log.info("index_recent: done")
    except Exception as e:
        log.error("index_recent failed: %s", e)


def job_update_style() -> None:
    try:
        from zara.core.profile import update_style
        update_style()
        log.info("update_style: done")
    except Exception as e:
        log.error("update_style failed: %s", e)


def job_update_profile() -> None:
    try:
        from zara.core.profile import update_profile
        results = update_profile(section="all")
        log.info("update_profile: updated %d sections", len(results))
    except Exception as e:
        log.error("update_profile failed: %s", e)


def main() -> None:
    log.info("Zara background worker starting…")

    scheduler.add_job(
        job_index_recent,
        IntervalTrigger(minutes=30),
        id="index_recent",
        next_run_time=None,  # don't run immediately on start
    )
    scheduler.add_job(
        job_update_style,
        IntervalTrigger(hours=6),
        id="update_style",
    )
    scheduler.add_job(
        job_update_profile,
        IntervalTrigger(hours=24),
        id="update_profile",
    )

    log.info("Scheduler running. Jobs: index(30m), style(6h), profile(24h)")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        log.info("Worker stopped.")


if __name__ == "__main__":
    main()
