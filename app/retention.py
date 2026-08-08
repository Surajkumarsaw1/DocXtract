"""Deletes old job records and their storage objects so a leaked job_id (or
owner_token) stops being useful over time, and so Postgres/storage usage
stays bounded — see docs/reviews/security-review.md finding 1.

Run from worker.py's burst cycle (cron-scheduled), not the request path:
deleting rows and storage objects is pure cleanup with no user-visible
urgency, so it shouldn't add latency or failure modes to an upload request.
"""

import logging
from datetime import datetime, timedelta, timezone

from app.config import Config
from app.db import ExtractionResult, Job, SessionLocal
from app.logging_config import get_logger, log
from app.storage import delete_image

logger = get_logger("retention")


def delete_expired_jobs() -> int:
    """Returns the number of jobs deleted."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=Config.JOB_RETENTION_DAYS)
    deleted = 0

    with SessionLocal() as session:
        expired_jobs = session.query(Job).filter(Job.created_at < cutoff).all()

        for job in expired_jobs:
            for key in (job.image_key, job.example_image_key):
                if not key:
                    continue
                try:
                    delete_image(key)
                except Exception as exc:
                    log(
                        logger,
                        logging.WARNING,
                        "retention.storage_delete_failed",
                        job_id=str(job.id),
                        error_type=type(exc).__name__,
                    )

            session.query(ExtractionResult).filter_by(job_id=job.id).delete()
            session.delete(job)
            deleted += 1

        session.commit()

    if deleted:
        log(logger, logging.INFO, "retention.deleted_expired_jobs", count=deleted)
    return deleted
