import pytest

from app.storage import create_download_url

pytestmark = pytest.mark.unit


def test_create_download_url_is_limited_to_requested_object(monkeypatch):
    from app import storage
    from app.config import Config

    captured = {}

    def fake_presign(operation, **kwargs):
        captured["operation"] = operation
        captured.update(kwargs)
        return "https://storage.example/signed"

    monkeypatch.setattr(Config, "STORAGE_BUCKET", "uploads")
    monkeypatch.setattr(storage._client, "generate_presigned_url", fake_presign)

    result = create_download_url("uploads/one.png")

    assert result == "https://storage.example/signed"
    assert captured == {
        "operation": "get_object",
        "Params": {"Bucket": "uploads", "Key": "uploads/one.png"},
        "ExpiresIn": 300,
    }
