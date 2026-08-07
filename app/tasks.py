import mimetypes

from rq import get_current_job

from app.db import ExtractionResult, Job, SessionLocal
from app.gemini_client import TABLE_EXTRACTION_PROMPT, ExampleImage, extract
from app.schemas import CUSTOM_SCHEMA_NAME, get_schema
from app.storage import download_image


def process_job(job_id: str) -> None:
    """Runs under RQ. Unhandled exceptions (429/5xx from Gemini) propagate so
    RQ's Retry(max=3, interval=[10, 30, 60]) backoff, set at enqueue time, kicks in.
    """
    with SessionLocal() as session:
        job = session.get(Job, job_id)
        if job is None:
            return

        job.status = "processing"
        job.attempts += 1
        session.commit()

        try:
            image_bytes = download_image(job.image_key)
            mime_type = mimetypes.guess_type(job.image_key)[0] or "image/jpeg"
            schema = get_schema(job.schema_name, job.custom_fields)

            example = None
            if job.example_image_key:
                example_bytes = download_image(job.example_image_key)
                example_mime_type = mimetypes.guess_type(job.example_image_key)[0] or "image/jpeg"
                example = ExampleImage(
                    image_bytes=example_bytes,
                    mime_type=example_mime_type,
                    expected_output=job.example_expected_output or "(see field values shown in the image)",
                )

            if job.schema_name == CUSTOM_SCHEMA_NAME:
                result = extract(
                    image_bytes, mime_type, job.model_name, schema, prompt=TABLE_EXTRACTION_PROMPT, example=example
                )
            else:
                result = extract(image_bytes, mime_type, job.model_name, schema, example=example)

            session.add(
                ExtractionResult(
                    job_id=job.id,
                    result_json=result.data,
                    model_used=job.model_name,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                )
            )
            job.status = "done"
            job.error = None
            session.commit()

        except Exception as exc:
            rq_job = get_current_job()
            retries_left = rq_job.retries_left if rq_job else 0
            job.status = "queued" if retries_left else "failed"
            job.error = str(exc)
            session.commit()
            raise
