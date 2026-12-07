import time

import redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job as RQJob

from app.config import Config

redis_conn = redis.from_url(Config.REDIS_URL)
job_queue = Queue("extraction", connection=redis_conn)


def enqueue_due_retries(queue: Queue = job_queue) -> int:
    """Move retries whose backoff has elapsed from the scheduled registry back
    onto the queue. Returns how many were moved.

    RQ's Retry(interval=[...]) parks a failed job in the ScheduledJobRegistry,
    and only RQ's scheduler (work(with_scheduler=True)) ever moves it back.
    Neither of our consumers runs that scheduler — the in-request drain can't
    (it needs a long-lived process and takes a Redis lock), and the cron burst
    worker exits before any backoff elapses — so without this a retried job
    sits as "queued" until reconcile.py's stale timeout notices it.

    ZREM is the claim: when the fast-path thread and a cron tick race on the
    same job, only the caller whose ZREM removed it enqueues it, so a retry is
    never run twice. A crash between ZREM and enqueue loses the RQ entry but
    not the DB row, which reconcile.py then requeues as stale.
    """
    registry = queue.scheduled_job_registry
    moved = 0
    for job_id in registry.get_jobs_to_schedule():
        if not registry.remove(job_id):
            continue  # another consumer claimed it first
        try:
            job = RQJob.fetch(job_id, connection=queue.connection)
        except NoSuchJobError:
            continue  # expired or deleted meanwhile; nothing to run
        queue.enqueue_job(job)
        moved += 1
    return moved


def seconds_until_next_retry(queue: Queue = job_queue) -> float | None:
    """Seconds until the earliest scheduled retry is due (0 if already due),
    or None when no retry is waiting."""
    registry = queue.scheduled_job_registry
    earliest = queue.connection.zrange(registry.key, 0, 0, withscores=True)
    if not earliest:
        return None
    return max(0.0, earliest[0][1] - time.time())
