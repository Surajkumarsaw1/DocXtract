"""Safety net for jobs that stall regardless of cause — a dead background
thread, a killed worker process, a quota-exhausted job waiting for a later
retry. None of RQ's own retry logic helps here, since retries only fire when
process_job itself raises; a job that never starts (or that we deliberately
requeue without raising, see app/tasks.py's QuotaExhaustedError handling)
needs something else to notice it hasn't moved and act.

Call requeue_stale_jobs() from anything that already runs regularly
(worker.py's burst loop, and opportunistically in api.py) rather than
running a dedicated always-on process for it.
"""

import logging

from rq import Retry

from app.config import Config
from app.db import Job, SessionLocal
from app.logging_config import get_logger, log
from app.queue import job_queue

logger = get_logger("reconcile")


def requeue_stale_jobs() -> int:
    """Returns the number of stale jobs acted on (requeued or failed)."""
    acted_on = 0

    with SessionLocal() as session:
        # FOR UPDATE SKIP LOCKED: the in-request fast-path thread and a
        # concurrent cron/local-worker tick can both call this at once. Without
        # a row lock, both could read the same stale job before either commits
        # and both enqueue a duplicate process_job task for it. SKIP LOCKED
        # (rather than plain FOR UPDATE) means the second caller just skips
        # rows the first is already handling instead of blocking on them.
        stale_jobs = (
            session.query(Job)
            .filter(Job.status.in_(["queued", "processing"]))
            .with_for_update(skip_locked=True)
            .all()
        )

        for job in stale_jobs:
            age_seconds = _age_seconds(job)
            if age_seconds < Config.STALE_JOB_TIMEOUT_SECONDS:
                continue

            acted_on += 1
            if job.attempts >= Config.MAX_JOB_ATTEMPTS:
                job.status = "failed"
                job.error = "stale: no worker completed this job"
                log(logger, logging.ERROR, "reconcile.failed_stale", job_id=str(job.id), attempts=job.attempts)
            else:
                # Counts as an attempt even though process_job never ran —
                # otherwise a job that's stale because it never starts (e.g.
                # every consumer dies before dequeue) has attempts stuck at 0
                # forever, since that counter only increments inside
                # process_job itself, and would cycle
                # queued -> stale -> requeued indefinitely instead of ever
                # reaching MAX_JOB_ATTEMPTS and terminating as failed.
                job.attempts += 1
                job.status = "queued"
                log(logger, logging.WARNING, "reconcile.requeued_stale", job_id=str(job.id), attempts=job.attempts)
                job_queue.enqueue(
                    "app.tasks.process_job",
                    str(job.id),
                    retry=Retry(max=3, interval=[10, 30, 60]),
                )

        session.commit()

    return acted_on


def _age_seconds(job: Job) -> float:
    from datetime import datetime, timezone

    updated_at = job.updated_at
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - updated_at).total_seconds()
