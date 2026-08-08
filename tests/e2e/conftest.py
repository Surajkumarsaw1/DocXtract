"""E2E tests hit the dockerized web service (docker-compose.test.yml's
`web` container) over real HTTP, with a live `worker` container polling
Redis/Postgres — nothing here imports app.* directly, since the point is to
exercise the actual deployed process boundary (gunicorn, RQ dequeue, worker
burst loop), not the Python objects in-process.

Requires: docker compose -f docker-compose.test.yml up -d --build
(see run_tests.sh / run_tests.ps1)

Gemini itself is NOT mocked here — process_job will actually call
gemini_client.extract() with GEMINI_API_KEY=test-gemini-key, which fails
against the real API. That failure is the expected, asserted-on outcome for
e2e tests below (job ends up "failed"/retried) rather than "done" — e2e
value here is proving the HTTP -> queue -> worker -> DB pipeline actually
moves a job through its states in a real deployment, not proving Gemini
extraction accuracy (unit/integration tests already do that with a mock).
"""

import time

import pytest
import requests

BASE_URL = "http://localhost:58000"


@pytest.fixture(scope="session", autouse=True)
def _wait_for_web_service():
    _wait_for_http(f"{BASE_URL}/api/v1/models", attempts=60)


def _wait_for_http(url: str, attempts: int = 30):
    last_exc = None
    for _ in range(attempts):
        try:
            resp = requests.get(url, timeout=2)
            if resp.status_code < 500:
                return
        except requests.RequestException as exc:  # noqa: BLE001
            last_exc = exc
        time.sleep(1)
    raise RuntimeError(
        f"{url} not reachable after {attempts}s — is `docker compose -f docker-compose.test.yml up -d --build` running?"
    ) from last_exc


def poll_until(predicate, timeout_s: float = 60, interval_s: float = 1.5):
    deadline = time.monotonic() + timeout_s
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last is not None:
            return last
        time.sleep(interval_s)
    raise TimeoutError(f"condition not met within {timeout_s}s (last observed: {last!r})")
