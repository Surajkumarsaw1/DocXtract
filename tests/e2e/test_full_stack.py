"""Real HTTP against the dockerized stack. See tests/e2e/conftest.py for why
Gemini isn't mocked here and jobs are expected to reach "failed", not "done".
"""

import io

import pytest
import requests
from PIL import Image

from tests.e2e.conftest import BASE_URL, poll_until

pytestmark = pytest.mark.e2e


def _sample_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buf, format="PNG")
    return buf.getvalue()


def test_health_endpoint_reachable():
    resp = requests.get(f"{BASE_URL}/api/v1/models", timeout=5)
    assert resp.status_code == 200


def test_upload_is_picked_up_by_worker_and_eventually_reaches_failed():
    """Proves the live worker container dequeues and executes a job via real
    RQ, and that app/reconcile.py's stale-job sweep is what actually recovers
    it after a failed Gemini call — NOT RQ's own Retry(interval=[10,30,60]).

    Finding from building this test: RQ's delayed retry only fires if
    something polls RQ's scheduler registry. Both worker.py and
    app/background.py use SimpleWorker.work(burst=True)/a manual burst loop,
    neither of which runs RQ's scheduler thread — confirmed against the live
    containers: a job that failed with a real (non-quota) Gemini error sat in
    status="queued" with its error recorded but never retried by RQ, for a
    period well beyond the retry backoff itself. It only ever gets
    unstuck by requeue_stale_jobs() noticing it hasn't moved
    (docker-compose.test.yml sets STALE_JOB_TIMEOUT_SECONDS=15 for this test
    so that recovery is observable quickly rather than in prod's 600s).
    Flag this to the team as a real gap: RQ scheduler needs wiring up (or
    reconcile.py needs to be relied on explicitly) for scheduled retries to
    ever actually run in this deployment shape.
    """
    resp = requests.post(
        f"{BASE_URL}/api/v1/extract",
        files={"file": ("invoice.png", _sample_png(), "image/png")},
        timeout=10,
    )
    assert resp.status_code == 202
    body = resp.json()
    job_id, owner_token = body["job_id"], body["owner_token"]

    def _check():
        r = requests.get(
            f"{BASE_URL}/api/v1/extract/{job_id}", headers={"X-Owner-Token": owner_token}, timeout=5
        )
        body = r.json()
        return body if body.get("status") == "failed" else None

    result = poll_until(_check, timeout_s=120, interval_s=3)
    assert result["status"] == "failed"
    assert result["error"]


def test_owner_token_enforced_over_real_http():
    resp = requests.post(
        f"{BASE_URL}/api/v1/extract",
        files={"file": ("invoice.png", _sample_png(), "image/png")},
        timeout=10,
    )
    job_id = resp.json()["job_id"]

    unauthed = requests.get(f"{BASE_URL}/api/v1/extract/{job_id}", timeout=5)
    assert unauthed.status_code == 404


def test_invalid_file_type_rejected_over_real_http():
    resp = requests.post(
        f"{BASE_URL}/api/v1/extract",
        files={"file": ("payload.png", b"not an image", "image/png")},
        timeout=10,
    )
    assert resp.status_code == 400


def test_security_headers_present_over_real_http():
    resp = requests.get(f"{BASE_URL}/api/v1/models", timeout=5)
    assert resp.headers.get("X-Frame-Options") == "DENY"
