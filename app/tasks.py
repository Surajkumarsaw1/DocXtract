import logging
import mimetypes
import time

from rq import get_current_job

from app.cleaning import clean_result
from app.db import ExtractionResult, Job, SessionLocal
from app.gemini_client import TABLE_EXTRACTION_PROMPT, ExampleImage, QuotaExhaustedError, extract
from app.logging_config import get_logger, log
from app.schemas import CUSTOM_SCHEMA_NAME, get_schema
from app.storage import create_download_url

logger = get_logger("tasks")


def process_job(job_id: str) -> None:
    """Runs under RQ. Unhandled exceptions (429/5xx from Gemini) propagate so
    RQ's Retry(max=3, interval=[10, 30, 60]) backoff, set at enqueue time, kicks in.

    Logging here must never include result_json, example_expected_output, or
    raw file bytes — those can contain PII lifted straight from the uploaded
    document (vendor names, amounts, etc). Only job_id, status, model, timing,
    and error class/message are logged.
    """
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None:
            log(logger, logging.WARNING, "job.not_found", job_id=str(job_id))
            return

        job.status = "processing"
        job.attempts += 1
        session.commit()
        log(logger, logging.INFO, "job.processing", job_id=str(job.id), attempt=job.attempts, model=job.model_name)

        started = time.monotonic()
        try:
            image_url = create_download_url(job.image_key)
            mime_type = mimetypes.guess_type(job.image_key)[0] or "image/jpeg"
            schema = get_schema(job.schema_name, job.custom_fields)

            example = None
            if job.example_image_key:
                example_url = create_download_url(job.example_image_key)
                example_mime_type = mimetypes.guess_type(job.example_image_key)[0] or "image/jpeg"
                example = ExampleImage(
                    image_url=example_url,
                    mime_type=example_mime_type,
                    expected_output=job.example_expected_output or "(see field values shown in the image)",
                )

            if job.schema_name == CUSTOM_SCHEMA_NAME:
                result = extract(
                    image_url, mime_type, job.model_name, schema, prompt=TABLE_EXTRACTION_PROMPT, example=example
                )
            else:
                result = extract(image_url, mime_type, job.model_name, schema, example=example)

            cleaned_data = clean_result(result.data)

            session.add(
                ExtractionResult(
                    job_id=job.id,
                    result_json=cleaned_data,
                    model_used=result.model_used,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                )
            )
            job.status = "done"
            job.error = None
            session.commit()
            log(
                logger,
                logging.INFO,
                "job.done",
                job_id=str(job.id),
                model=result.model_used,
                duration_ms=round((time.monotonic() - started) * 1000),
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )

        except QuotaExhaustedError as exc:
            # Long-lived quota exhaustion (daily limit, or no short retryDelay
            # given) won't resolve within RQ's fast [10,30,60]s backoff, so
            # don't burn attempts on it — requeue without counting against
            # MAX_JOB_ATTEMPTS and let the stale-job reconciliation sweep
            # (app/reconcile.py, running on cron/local-worker cadence) retry
            # it later instead. job.attempts was already incremented above;
            # undo that since this isn't a real attempt at the API call cost.
            job.attempts -= 1
            job.status = "queued"
            job.error = "quota_exhausted: retrying automatically, may take longer than usual"
            session.commit()
            log(
                logger,
                logging.WARNING,
                "job.quota_exhausted",
                job_id=str(job.id),
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            # Deliberately not re-raised: RQ's own retry/backoff isn't the
            # right tool here (see above), so this ends the job run cleanly
            # rather than triggering RQ's fast retry schedule.

        except Exception as exc:
            rq_job = get_current_job()
            retries_left = rq_job.retries_left if rq_job else 0
            job.status = "queued" if retries_left else "failed"
            # job.error is returned verbatim to API clients (GET
            # /api/v1/extract/<job_id>) — store only the exception class, not
            # str(exc), since a raw exception message (e.g. from boto3) could
            # embed request internals we don't want exposed to callers. Full
            # detail still goes to the structured log below.
            job.error = f"{type(exc).__name__}: an internal error occurred"
            session.commit()
            log(
                logger,
                logging.ERROR,
                "job.error",
                job_id=str(job.id),
                error_type=type(exc).__name__,
                retries_left=retries_left,
                next_status=job.status,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            raise
