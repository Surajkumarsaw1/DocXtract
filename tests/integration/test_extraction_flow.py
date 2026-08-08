"""Integration tests: real Flask app + real Postgres/Redis/MinIO, Gemini
call mocked (see conftest.py's mock_extract). process_job is invoked
directly rather than via a live RQ worker, so these tests don't depend on
worker.py's cron/burst cadence — that path is covered by tests/e2e instead.
"""

import io
import uuid

import pytest

pytestmark = pytest.mark.integration


def _png_file(data: bytes, name: str = "invoice.png"):
    return (io.BytesIO(data), name)


def test_create_extraction_returns_job_id_and_owner_token(client, sample_image_bytes):
    resp = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 202
    body = resp.get_json()
    assert uuid.UUID(body["job_id"])
    assert uuid.UUID(body["owner_token"])
    assert body["status"] == "queued"


def test_create_extraction_rejects_non_image_bytes(client):
    resp = client.post(
        "/api/v1/extract",
        data={"file": _png_file(b"not an image", "invoice.png")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert "not a valid image" in resp.get_json()["error"]


def test_create_extraction_rejects_disallowed_extension(client, sample_image_bytes):
    resp = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes, "invoice.pdf")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert "unsupported" in resp.get_json()["error"]


def test_create_extraction_rejects_unknown_model_override(client, sample_image_bytes):
    resp = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes), "model_name": "not-a-real-model"},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert "unknown or inactive" in resp.get_json()["error"]


def test_create_extraction_accepts_active_model_override(client, sample_image_bytes, active_model):
    resp = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes), "model_name": active_model},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 202


def test_get_extraction_without_owner_token_returns_404(client, sample_image_bytes):
    create = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    job_id = create.get_json()["job_id"]

    resp = client.get(f"/api/v1/extract/{job_id}")
    assert resp.status_code == 404


def test_get_extraction_with_wrong_owner_token_returns_404(client, sample_image_bytes):
    create = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    job_id = create.get_json()["job_id"]

    resp = client.get(f"/api/v1/extract/{job_id}", headers={"X-Owner-Token": str(uuid.uuid4())})
    assert resp.status_code == 404


def test_get_extraction_with_correct_owner_token_succeeds(client, sample_image_bytes):
    create = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    body = create.get_json()

    resp = client.get(f"/api/v1/extract/{body['job_id']}", headers={"X-Owner-Token": body["owner_token"]})
    assert resp.status_code == 200
    assert resp.get_json()["status"] in ("queued", "processing", "done")


def test_full_pipeline_produces_downloadable_csv(client, sample_image_bytes, mock_extract):
    from app.tasks import process_job

    create = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    body = create.get_json()
    job_id, owner_token = body["job_id"], body["owner_token"]

    process_job(job_id)
    assert len(mock_extract) == 1

    status = client.get(f"/api/v1/extract/{job_id}", headers={"X-Owner-Token": owner_token})
    result = status.get_json()
    assert result["status"] == "done"
    assert result["result"]["vendor_name"] == "Test Vendor"

    csv_resp = client.get(f"/api/v1/extract/{job_id}/csv?owner_token={owner_token}")
    assert csv_resp.status_code == 200
    assert csv_resp.mimetype == "text/csv"
    assert "Test Vendor" in csv_resp.get_data(as_text=True)


def test_csv_download_wrong_owner_returns_404(client, sample_image_bytes, mock_extract):
    from app.tasks import process_job

    create = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    job_id = create.get_json()["job_id"]
    process_job(job_id)

    resp = client.get(f"/api/v1/extract/{job_id}/csv?owner_token={uuid.uuid4()}")
    assert resp.status_code == 404


def test_bulk_extraction_shares_one_owner_token(client, sample_image_bytes):
    resp = client.post(
        "/api/v1/extract/bulk",
        data={
            "files": [_png_file(sample_image_bytes, "a.png"), _png_file(sample_image_bytes, "b.png")]
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 202
    body = resp.get_json()
    assert len(body["job_ids"]) == 2
    owner_token = body["owner_token"]

    for job_id in body["job_ids"]:
        r = client.get(f"/api/v1/extract/{job_id}", headers={"X-Owner-Token": owner_token})
        assert r.status_code == 200


def test_bulk_upload_over_limit_rejected(client, sample_image_bytes):
    from app.config import Config

    files = [_png_file(sample_image_bytes, f"{i}.png") for i in range(Config.MAX_BULK_FILES + 1)]
    resp = client.post(
        "/api/v1/extract/bulk", data={"files": files}, content_type="multipart/form-data"
    )
    assert resp.status_code == 400


def test_example_expected_output_over_length_limit_rejected(client, sample_image_bytes):
    from app.config import Config

    resp = client.post(
        "/api/v1/extract",
        data={
            "file": _png_file(sample_image_bytes),
            "example_expected_output": "x" * (Config.MAX_EXAMPLE_OUTPUT_CHARS + 1),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    assert "exceeds" in resp.get_json()["error"]


def test_csv_formula_payload_is_sanitized_end_to_end(client, sample_image_bytes, monkeypatch):
    from app.gemini_client import ExtractionResponse
    from app.tasks import process_job

    def _malicious_extract(image_bytes, mime_type, model_name, schema, prompt=None, example=None):
        return ExtractionResponse(
            data={"vendor_name": "=SUM(1+1)", "line_items": []}, input_tokens=1, output_tokens=1
        )

    monkeypatch.setattr("app.tasks.extract", _malicious_extract)

    create = client.post(
        "/api/v1/extract",
        data={"file": _png_file(sample_image_bytes)},
        content_type="multipart/form-data",
    )
    body = create.get_json()
    process_job(body["job_id"])

    csv_resp = client.get(f"/api/v1/extract/{body['job_id']}/csv?owner_token={body['owner_token']}")
    csv_text = csv_resp.get_data(as_text=True)
    assert "'=SUM(1+1)" in csv_text
    data_line = csv_text.splitlines()[1]
    assert not data_line.startswith(("=", "+", "-", "@"))


def test_security_headers_present_on_response(client):
    resp = client.get("/api/v1/models")
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert "frame-ancestors 'none'" in resp.headers.get("Content-Security-Policy", "")
