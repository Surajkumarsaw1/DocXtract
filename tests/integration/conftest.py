"""Integration tests exercise the real Flask app against real Postgres,
Redis, and MinIO (S3-compatible) — started via docker-compose.test.yml.
Only the Gemini API call itself is mocked (app.tasks.extract), since it's
the one dependency that's genuinely external (cost, nondeterminism, network).

Run: docker compose -f docker-compose.test.yml up -d postgres redis minio test-setup
     then: pytest tests/integration -m integration
(see run_tests.sh / run_tests.ps1 for the full sequence)
"""

import io
import os
import uuid

import pytest
from PIL import Image

# Point at the docker-compose.test.yml service ports before any app.* import.
os.environ["DATABASE_URL"] = "postgresql+psycopg2://postgres:postgres@localhost:55432/postgres"
os.environ["REDIS_URL"] = "redis://localhost:56379/0"
os.environ["STORAGE_ACCESS_KEY_ID"] = "test-access-key"
os.environ["STORAGE_SECRET_ACCESS_KEY"] = "test-secret-key"
os.environ["STORAGE_BUCKET"] = "doc-extraction-uploads"
os.environ["STORAGE_ENDPOINT"] = "http://localhost:59000"
os.environ["STORAGE_REGION"] = "auto"
os.environ["GEMINI_API_KEY"] = "test-gemini-key"
os.environ["RATE_LIMIT_EXTRACT"] = "1000 per hour"
# Integration tests drive process_job directly against a mocked Gemini
# client for deterministic assertions — see app/background.py and
# app/config.py's DISABLE_BACKGROUND_DRAIN for why the fast-path thread
# must be off here (it would otherwise race these calls using the real,
# unmocked Gemini client).
os.environ["DISABLE_BACKGROUND_DRAIN"] = "1"


@pytest.fixture(scope="session")
def db_engine():
    from app.db import engine

    _wait_for_postgres(engine)
    return engine


def _wait_for_postgres(engine, attempts: int = 30):
    import time

    from sqlalchemy import text

    last_exc = None
    for _ in range(attempts):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            time.sleep(1)
    raise RuntimeError("Postgres not reachable — is docker-compose.test.yml running?") from last_exc


@pytest.fixture(scope="session", autouse=True)
def _ensure_schema(db_engine):
    # Runs the real Alembic migration chain (not Base.metadata.create_all)
    # so integration tests exercise the same schema-application path
    # production uses — docker-compose.test.yml's test-setup service already
    # does this too, but this fixture makes `pytest tests/integration` work
    # standalone against a bare postgres container as well.
    import os

    from alembic import command
    from alembic.config import Config as AlembicConfig

    alembic_cfg = AlembicConfig(os.path.join(os.path.dirname(__file__), "..", "..", "alembic.ini"))
    command.upgrade(alembic_cfg, "head")


@pytest.fixture
def flask_app():
    from wsgi import app as flask_app

    flask_app.config["TESTING"] = True
    return flask_app


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture
def db_session():
    from app.db import SessionLocal

    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def active_model(db_session):
    """Seeds one active ModelConfig row so resolve_model()'s validation path
    has something to accept, and cleans it up after the test.
    """
    from app.db import ModelConfig

    name = f"test-model-{uuid.uuid4().hex[:8]}"
    config = ModelConfig(name=name, provider="gemini", is_active=True, is_default=False)
    db_session.add(config)
    db_session.commit()
    yield name
    db_session.query(ModelConfig).filter_by(name=name).delete()
    db_session.commit()


@pytest.fixture
def sample_image_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color="white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def mock_extract(monkeypatch):
    """Patches the Gemini call at the seam app.tasks imports it through, so
    process_job runs its full real logic (DB writes, cleaning, CSV export)
    against a canned response instead of a real API call.
    """
    from app.gemini_client import ExtractionResponse

    calls = []

    def _fake_extract(image_bytes, mime_type, model_name, schema, prompt=None, example=None):
        calls.append(
            {"model_name": model_name, "prompt": prompt, "example": example, "mime_type": mime_type}
        )
        row_fields = getattr(schema, "model_fields", {})
        if "rows" in row_fields:
            data = {"rows": []}
        else:
            data = {name: None for name in row_fields if name != "line_items"}
            if "line_items" in row_fields:
                data["line_items"] = []
            data["vendor_name"] = "Test Vendor"
            data["total_amount"] = 100.5
        return ExtractionResponse(data=data, input_tokens=10, output_tokens=5)

    monkeypatch.setattr("app.tasks.extract", _fake_extract)
    return calls
