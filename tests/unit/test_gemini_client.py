import io
import json
from email.message import Message
from urllib.error import HTTPError

import pytest

from app.gemini_client import (
    EXTRACTION_PROMPT,
    ExampleImage,
    GeminiRelayError,
    QuotaExhaustedError,
    extract,
)
from app.schemas import InvoiceExtraction

pytestmark = pytest.mark.unit


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _configure_relay(monkeypatch):
    from app.config import Config

    monkeypatch.setattr(Config, "GEMINI_RELAY_URL", "https://relay.example/api/generate")
    monkeypatch.setattr(Config, "GEMINI_RELAY_TOKEN", "shared-secret")


def test_extract_sends_signed_urls_and_schema_to_relay(monkeypatch):
    _configure_relay(monkeypatch)
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return _Response(
            json.dumps(
                {
                    "data": {"vendor_name": "Acme", "line_items": []},
                    "input_tokens": 15,
                    "output_tokens": 6,
                }
            ).encode()
        )

    monkeypatch.setattr("app.gemini_client.urlopen", fake_urlopen)
    example = ExampleImage(
        image_url="https://storage.example/example?signature=secret",
        mime_type="image/png",
        expected_output="reference",
    )

    result = extract(
        "https://storage.example/target?signature=secret",
        "image/jpeg",
        "gemini-test",
        InvoiceExtraction,
        example=example,
    )

    request_payload = json.loads(captured["request"].data)
    assert captured["request"].get_header("Authorization") == "Bearer shared-secret"
    assert request_payload["image_url"] == "https://storage.example/target?signature=secret"
    assert request_payload["example"]["image_url"] == "https://storage.example/example?signature=secret"
    assert request_payload["response_schema"] == InvoiceExtraction.model_json_schema()
    assert request_payload["prompt"] == EXTRACTION_PROMPT
    assert "image_bytes" not in request_payload
    assert result.data["vendor_name"] == "Acme"
    assert result.input_tokens == 15
    assert result.output_tokens == 6


@pytest.mark.parametrize(
    "error_details",
    [
        {"error": {"message": "quota exhausted"}},
        {
            "error": {
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.RetryInfo",
                        "retryDelay": "3600s",
                    }
                ]
            }
        },
        {
            "error": {
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.RetryInfo",
                        "retryDelay": "10s",
                    },
                    {
                        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": "GenerateRequestsPerDay"}],
                    },
                ]
            }
        },
    ],
)
def test_long_or_daily_quota_errors_keep_quota_handling_in_main_backend(monkeypatch, error_details):
    _configure_relay(monkeypatch)

    def fake_urlopen(request, timeout):
        assert timeout > 0
        raise HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            Message(),
            _Response(json.dumps(error_details).encode()),
        )

    monkeypatch.setattr("app.gemini_client.urlopen", fake_urlopen)

    with pytest.raises(QuotaExhaustedError):
        extract("https://storage.example/image", "image/png", "gemini-test", InvoiceExtraction)


def test_short_rate_limit_remains_an_rq_retryable_error(monkeypatch):
    _configure_relay(monkeypatch)
    error_details = {
        "error": {
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.RetryInfo",
                    "retryDelay": "10s",
                }
            ]
        }
    }

    def fake_urlopen(request, timeout):
        assert timeout > 0
        raise HTTPError(
            request.full_url,
            429,
            "Too Many Requests",
            Message(),
            _Response(json.dumps(error_details).encode()),
        )

    monkeypatch.setattr("app.gemini_client.urlopen", fake_urlopen)

    with pytest.raises(GeminiRelayError) as exc_info:
        extract("https://storage.example/image", "image/png", "gemini-test", InvoiceExtraction)

    assert exc_info.value.code == 429
