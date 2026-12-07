import io
import logging
import re
import uuid
from pathlib import Path

from flask import Blueprint, Response, jsonify, render_template, request
from PIL import Image, UnidentifiedImageError
from rq import Retry
from werkzeug.datastructures import FileStorage

from app.background import trigger_drain
from app.config import Config
from app.csv_export import result_to_rows, rows_to_csv
from app.db import ExtractionResult, Job, ModelConfig, SessionLocal
from app.limiter import limiter
from app.logging_config import get_logger, log
from app.model_resolver import InvalidModelError, resolve_model
from app.queue import job_queue
from app.reconcile import requeue_stale_jobs
from app.schemas import CUSTOM_SCHEMA_NAME, InvoiceExtraction, get_field_order
from app.storage import upload_image

api = Blueprint("api", __name__)
logger = get_logger("api")


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def _parse_fields(raw: str) -> list[str]:
    parts = re.split(r"[\t,\n]+", raw)
    return [p.strip() for p in parts if p.strip()]


class UploadError(Exception):
    def __init__(self, message: str, status: int = 400):
        self.message = message
        self.status = status


def _upload_and_validate(file: FileStorage, label: str = "file") -> str:
    if not file.filename:
        raise UploadError(f"missing {label}")
    if not _allowed_file(file.filename):
        raise UploadError(f"unsupported {label} type")

    file_bytes = file.read()
    if len(file_bytes) > Config.MAX_UPLOAD_MB * 1024 * 1024:
        raise UploadError(f"{label} exceeds {Config.MAX_UPLOAD_MB}MB limit")

    try:
        Image.open(io.BytesIO(file_bytes)).verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise UploadError(f"{label} is not a valid image") from exc

    extension = file.filename.rsplit(".", 1)[1].lower()
    return upload_image(file_bytes, extension)


def _upload_shared_example() -> str | None:
    """Uploads the request's example_file once. Callers processing multiple
    target files (bulk mode) must call this once and reuse the returned key —
    FileStorage.read() consumes the underlying stream, so re-reading the same
    example_file per target file would silently yield an empty upload on the
    second and later calls.
    """
    example_file = request.files.get("example_file")
    if example_file is not None and example_file.filename:
        return _upload_and_validate(example_file, label="example file")
    return None


def _create_job(session, file: FileStorage, example_image_key: str | None, owner_token: uuid.UUID) -> Job:
    image_key = _upload_and_validate(file)

    model_override = request.form.get("model_name")
    try:
        model_name = resolve_model(model_override)
    except InvalidModelError as exc:
        raise UploadError(str(exc)) from exc

    fields_raw = request.form.get("fields", "").strip()
    custom_fields = _parse_fields(fields_raw) if fields_raw else None
    schema_name = CUSTOM_SCHEMA_NAME if custom_fields else request.form.get("schema_name", "default_invoice_v1")

    example_expected_output = request.form.get("example_expected_output", "").strip() or None
    if example_expected_output and len(example_expected_output) > Config.MAX_EXAMPLE_OUTPUT_CHARS:
        raise UploadError(f"example_expected_output exceeds {Config.MAX_EXAMPLE_OUTPUT_CHARS} characters")

    job = Job(
        owner_token=owner_token,
        image_key=image_key,
        model_name=model_name,
        schema_name=schema_name,
        custom_fields=custom_fields,
        example_image_key=example_image_key,
        example_expected_output=example_expected_output,
    )
    session.add(job)
    return job


def _enqueue(job_id: uuid.UUID) -> None:
    job_queue.enqueue(
        "app.tasks.process_job",
        str(job_id),
        retry=Retry(max=3, interval=[10, 30, 60]),
    )


def _reconcile_then_drain() -> None:
    # Cheap bounded query — safe to run inline on the request path. Catches
    # staleness fast while the service happens to be awake, rather than
    # waiting for the next cron/local-worker cycle to notice.
    try:
        requeue_stale_jobs()
    except Exception as exc:
        log(logger, logging.WARNING, "reconcile.inline_failed", error_type=type(exc).__name__)
    trigger_drain()


@api.get("/")
def index():
    return render_template(
        "index.html",
        max_bulk_files=Config.MAX_BULK_FILES,
        allowed_extensions=sorted(Config.ALLOWED_EXTENSIONS),
        max_upload_mb=Config.MAX_UPLOAD_MB,
        default_fields=list(InvoiceExtraction.model_fields.keys()),
        retention_days=Config.JOB_RETENTION_DAYS,
        asset_version=_asset_version(),
    )


def _asset_version() -> int:
    """Newest mtime of app.js/style.css, appended as ?v= to their URLs so
    browsers fetch the new file after a deploy instead of a cached one."""
    static = Path(api.root_path) / "static"
    return max(int((static / name).stat().st_mtime) for name in ("app.js", "style.css"))


@api.post("/api/v1/extract")
@limiter.limit(Config.RATE_LIMIT_EXTRACT)
def create_extraction():
    if "file" not in request.files:
        return jsonify({"error": "missing file"}), 400

    owner_token = uuid.uuid4()
    try:
        example_image_key = _upload_shared_example()
        with SessionLocal() as session:
            job = _create_job(session, request.files["file"], example_image_key, owner_token)
            session.commit()
            job_id = job.id
    except UploadError as exc:
        log(logger, logging.WARNING, "extract.upload_rejected", reason=exc.message)
        return jsonify({"error": exc.message}), exc.status

    _enqueue(job_id)
    log(logger, logging.INFO, "extract.enqueued", job_id=str(job_id))
    _reconcile_then_drain()
    return jsonify({"job_id": str(job_id), "owner_token": str(owner_token), "status": "queued"}), 202


@api.post("/api/v1/extract/bulk")
@limiter.limit(Config.RATE_LIMIT_EXTRACT)
def create_bulk_extraction():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "missing files"}), 400
    if len(files) > Config.MAX_BULK_FILES:
        return jsonify({"error": f"bulk upload limited to {Config.MAX_BULK_FILES} files"}), 400

    owner_token = uuid.uuid4()
    try:
        example_image_key = _upload_shared_example()
        with SessionLocal() as session:
            jobs = [_create_job(session, f, example_image_key, owner_token) for f in files]
            session.commit()
            job_ids = [job.id for job in jobs]
    except UploadError as exc:
        log(logger, logging.WARNING, "extract.bulk_upload_rejected", reason=exc.message)
        return jsonify({"error": exc.message}), exc.status

    for job_id in job_ids:
        _enqueue(job_id)

    log(logger, logging.INFO, "extract.bulk_enqueued", job_count=len(job_ids))
    _reconcile_then_drain()
    return jsonify(
        {"job_ids": [str(jid) for jid in job_ids], "owner_token": str(owner_token), "status": "queued"}
    ), 202


def _owner_token_from_request() -> uuid.UUID | None:
    raw = request.headers.get("X-Owner-Token") or request.args.get("owner_token")
    if not raw:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def _load_owned_job(session, job_uuid: uuid.UUID) -> tuple[Job | None, tuple | None]:
    """Looks up a job and checks the caller-supplied owner token against it.
    Returns (job, None) on success or (None, (response, status)) to return
    directly. A missing/wrong token gets the same 404 as a nonexistent job so
    guessing job_ids can't be used to distinguish "exists" from "not mine".
    """
    job = session.get(Job, job_uuid)
    if job is None:
        return None, (jsonify({"error": "job not found"}), 404)

    token = _owner_token_from_request()
    if token is None or token != job.owner_token:
        return None, (jsonify({"error": "job not found"}), 404)

    return job, None


@api.get("/api/v1/extract/<job_id>")
def get_extraction(job_id: str):
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        return jsonify({"error": "invalid job_id"}), 400

    with SessionLocal() as session:
        job, error = _load_owned_job(session, job_uuid)
        if error:
            return error

        response = {"status": job.status}
        if job.status == "failed":
            response["error"] = job.error
        elif job.status == "queued" and job.error and job.error.startswith("quota_exhausted:"):
            # Not a failure — job.status is deliberately kept "queued" so it
            # stays in the normal polling/retry path (see app/tasks.py's
            # QuotaExhaustedError handling) — but the frontend still needs
            # the reason to show something more honest than a bare "Queued".
            response["error"] = job.error
        elif job.status == "done":
            result = _latest_result(session, job.id)
            if result:
                response["result"] = result.result_json
                response["model_used"] = result.model_used
                # Gemini's response_schema constrains field *names*, not JSON
                # emission order, so the raw result's key order is not
                # reliable (observed: inconsistent column order for custom
                # fields). field_order is the user's actual requested order
                # (or the fixed schema's declared order) — the frontend
                # should use this to order table columns, not Object.keys().
                response["field_order"] = get_field_order(job.schema_name, job.custom_fields)
                # The exact rows the CSV download will contain, so the page
                # shows what the user is about to download.
                response["rows"] = result_to_rows(result.result_json, response["field_order"])

        return jsonify(response)


def _latest_result(session, job_id: uuid.UUID) -> ExtractionResult | None:
    return (
        session.query(ExtractionResult)
        .filter_by(job_id=job_id)
        .order_by(ExtractionResult.created_at.desc())
        .first()
    )


@api.get("/api/v1/extract/<job_id>/csv")
def get_extraction_csv(job_id: str):
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        return jsonify({"error": "invalid job_id"}), 400

    with SessionLocal() as session:
        job, error = _load_owned_job(session, job_uuid)
        if error:
            return error
        if job.status != "done":
            return jsonify({"error": f"job is not done (status: {job.status})"}), 409

        result = _latest_result(session, job.id)
        if result is None:
            return jsonify({"error": "no result available"}), 404

        field_order = get_field_order(job.schema_name, job.custom_fields)
        rows = result_to_rows(result.result_json, field_order)

    csv_text = rows_to_csv(rows)
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=extraction-{job_id}.csv"},
    )


@api.get("/api/v1/extract/csv")
def get_bulk_extraction_csv():
    job_ids_raw = request.args.get("job_ids", "")
    job_ids = [j.strip() for j in job_ids_raw.split(",") if j.strip()]
    if not job_ids:
        return jsonify({"error": "missing job_ids query param (comma-separated)"}), 400

    try:
        job_uuids = [uuid.UUID(j) for j in job_ids]
    except ValueError:
        return jsonify({"error": "invalid job_id in job_ids"}), 400

    token = _owner_token_from_request()
    if token is None:
        return jsonify({"error": "job not found"}), 404

    all_rows: list[dict] = []
    field_order: list[str] = []
    with SessionLocal() as session:
        for job_uuid in job_uuids:
            job = session.get(Job, job_uuid)
            if job is None or job.owner_token != token or job.status != "done":
                continue
            result = _latest_result(session, job.id)
            if result is None:
                continue
            if not field_order:
                # Bulk uploads share one fields/example_image submission
                # across the whole batch (see _upload_shared_example), so
                # every job in a given bulk request has the same
                # schema_name/custom_fields — the first completed job's
                # order is the batch's order.
                field_order = get_field_order(job.schema_name, job.custom_fields)
            for row in result_to_rows(result.result_json, field_order):
                all_rows.append({"source_file": job.image_key, **row})

    if not all_rows:
        return jsonify({"error": "no completed jobs with results found for the given job_ids"}), 404

    csv_text = rows_to_csv(all_rows)
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=extraction-bulk.csv"},
    )


@api.get("/api/v1/models")
def list_models():
    with SessionLocal() as session:
        configs = session.query(ModelConfig).filter_by(is_active=True).all()
        return jsonify(
            [
                {"name": m.name, "provider": m.provider, "is_default": m.is_default}
                for m in configs
            ]
        )
