"""Root conftest. app/config.py reads required env vars at import time
(Config.GEMINI_API_KEY = os.environ["GEMINI_API_KEY"], etc.), so dummy
values must be set before the first `import app...` anywhere in the suite
— including collection of unit tests that never touch a real service.
Integration/e2e tests override these via docker-compose.test.yml's real
service URLs (see tests/integration/conftest.py).
"""

import os

os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("DEFAULT_GEMINI_MODEL", "gemini-3.5-flash-lite")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://postgres:postgres@localhost:55432/postgres")
os.environ.setdefault("REDIS_URL", "redis://localhost:56379/0")
os.environ.setdefault("STORAGE_ACCESS_KEY_ID", "test-access-key")
os.environ.setdefault("STORAGE_SECRET_ACCESS_KEY", "test-secret-key")
os.environ.setdefault("STORAGE_BUCKET", "doc-extraction-uploads")
os.environ.setdefault("STORAGE_ENDPOINT", "http://localhost:59000")
os.environ.setdefault("STORAGE_REGION", "auto")

import pytest  # noqa: E402


@pytest.fixture
def app():
    """Bare Flask app for request-context-only tests (header/query-param
    parsing, template rendering) — does not touch Postgres/Redis/storage.
    """
    from wsgi import app as flask_app

    flask_app.config["TESTING"] = True
    return flask_app
