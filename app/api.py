import re
import uuid

from flask import Blueprint, jsonify, render_template, request
from rq import Retry

from app.config import Config
from app.db import ExtractionResult, Job, ModelConfig, SessionLocal
from app.model_resolver import resolve_model
from app.queue import job_queue
from app.schemas import CUSTOM_SCHEMA_NAME
from app.storage import upload_image

api = Blueprint("api", __name__)


def _allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in Config.ALLOWED_EXTENSIONS


def _parse_fields(raw: str) -> list[str]:
    parts = re.split(r"[\t,\n]+", raw)
    return [p.strip() for p in parts if p.strip()]


@api.get("/")
def index():
    return render_template("index.html")


@api.post("/api/v1/extract")
def create_extraction():
    if "file" not in request.files:
        return jsonify({"error": "missing file"}), 400

    file = request.files["file"]
    if file.filename == "" or not _allowed_file(file.filename):
        return jsonify({"error": "unsupported file type"}), 400

    file_bytes = file.read()
    if len(file_bytes) > Config.MAX_UPLOAD_MB * 1024 * 1024:
        return jsonify({"error": f"file exceeds {Config.MAX_UPLOAD_MB}MB limit"}), 400

    extension = file.filename.rsplit(".", 1)[1].lower()
    image_key = upload_image(file_bytes, extension)

    model_override = request.form.get("model_name")
    model_name = resolve_model(model_override)

    fields_raw = request.form.get("fields", "").strip()
    custom_fields = _parse_fields(fields_raw) if fields_raw else None
    schema_name = CUSTOM_SCHEMA_NAME if custom_fields else request.form.get("schema_name", "default_invoice_v1")

    example_image_key = None
    example_file = request.files.get("example_file")
    if example_file is not None and example_file.filename:
        if not _allowed_file(example_file.filename):
            return jsonify({"error": "unsupported example file type"}), 400
        example_bytes = example_file.read()
        if len(example_bytes) > Config.MAX_UPLOAD_MB * 1024 * 1024:
            return jsonify({"error": f"example file exceeds {Config.MAX_UPLOAD_MB}MB limit"}), 400
        example_extension = example_file.filename.rsplit(".", 1)[1].lower()
        example_image_key = upload_image(example_bytes, example_extension)

    example_expected_output = request.form.get("example_expected_output", "").strip() or None

    with SessionLocal() as session:
        job = Job(
            image_key=image_key,
            model_name=model_name,
            schema_name=schema_name,
            custom_fields=custom_fields,
            example_image_key=example_image_key,
            example_expected_output=example_expected_output,
        )
        session.add(job)
        session.commit()
        job_id = job.id

    job_queue.enqueue(
        "app.tasks.process_job",
        str(job_id),
        retry=Retry(max=3, interval=[10, 30, 60]),
    )

    return jsonify({"job_id": str(job_id), "status": "queued"}), 202


@api.get("/api/v1/extract/<job_id>")
def get_extraction(job_id: str):
    try:
        job_uuid = uuid.UUID(job_id)
    except ValueError:
        return jsonify({"error": "invalid job_id"}), 400

    with SessionLocal() as session:
        job = session.get(Job, job_uuid)
        if job is None:
            return jsonify({"error": "job not found"}), 404

        response = {"status": job.status}
        if job.status == "failed":
            response["error"] = job.error
        elif job.status == "done":
            result = (
                session.query(ExtractionResult)
                .filter_by(job_id=job.id)
                .order_by(ExtractionResult.created_at.desc())
                .first()
            )
            if result:
                response["result"] = result.result_json
                response["model_used"] = result.model_used

        return jsonify(response)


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
