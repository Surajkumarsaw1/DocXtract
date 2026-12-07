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
from app.queue import enqueue_due_retries, redis_conn
from app.reconcile import requeue_stale_jobs
from app.retention import delete_expired_jobs

if __name__ == "__main__":
    configure_logging()
    logger = get_logger("worker")

    # Runs every burst (i.e. every cron tick / local-worker cycle) so stale
    # jobs — dropped by a dead in-request thread, a killed process, or a
    # deliberate quota-exhaustion requeue — get noticed and retried/failed
    # even if nothing else ever picks them up. See app/reconcile.py.
    requeued_count = requeue_stale_jobs()
    if requeued_count:
        log(logger, logging.INFO, "worker.reconciled_stale", count=requeued_count)

    deleted_count = delete_expired_jobs()
    if deleted_count:
        log(logger, logging.INFO, "worker.retention_deleted", count=deleted_count)

    # Retries whose backoff has elapsed since the last tick: this burst worker
    # runs without RQ's scheduler, so nothing else would re-enqueue them.
    retried_count = enqueue_due_retries()
    if retried_count:
        log(logger, logging.INFO, "worker.retries_enqueued", count=retried_count)

    worker = SimpleWorker(["extraction"], connection=redis_conn)
    log(logger, logging.INFO, "worker.burst_start")
    worker.work(burst=True)
    log(logger, logging.INFO, "worker.burst_end")
