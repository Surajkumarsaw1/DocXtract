"""Burst-mode RQ worker: drains the queue then exits.

Run on a schedule (see .github/workflows/worker.yml) rather than as a
long-lived process, since free hosting tiers don't offer an always-on
worker slot. `burst=True` makes RQ process everything currently queued
and return instead of blocking on BRPOP indefinitely.

Uses SimpleWorker (runs jobs in-process, no os.fork) since the default
Worker requires fork — unavailable on Windows and unnecessary for a
short-lived burst run in CI (ubuntu-latest also works fine with either).
"""

import logging

from rq import SimpleWorker

from app.logging_config import configure_logging, get_logger, log
from app.queue import redis_conn

if __name__ == "__main__":
    configure_logging()
    logger = get_logger("worker")
    worker = SimpleWorker(["extraction"], connection=redis_conn)
    log(logger, logging.INFO, "worker.burst_start")
    worker.work(burst=True)
    log(logger, logging.INFO, "worker.burst_end")
