import io
import json
from email.message import Message
from types import SimpleNamespace

import pytest

from gemini_relay.api import generate

pytestmark = pytest.mark.unit


class _HandlerHarness(generate.handler):
    def __init__(self, headers, body=b""):
        self.headers = headers
        self.rfile = io.BytesIO(body)
        self.output = io.BytesIO()
        self.wfile = self.output
        self.response_status = None
        self.response_headers = {}

    def send_response(self, code, message=None):
        self.response_status = code
        self.response_message = message

    def send_header(self, keyword, value):
        self.response_headers[keyword] = value

    def end_headers(self):
        pass


def test_relay_fetches_images_and_makes_one_gemini_call(monkeypatch):
    fetched_urls = []
    gemini_calls = []

    def fake_download(url):
        fetched_urls.append(url)
        return url.encode()

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["api_key"] == "relay-key"

            class Models:
                def generate_content(self, **kwargs):
                    gemini_calls.append(kwargs)
                    return SimpleNamespace(
                        parsed={"vendor_name": "Acme"},
                        text='{"vendor_name":"Acme"}',
                        usage_metadata=SimpleNamespace(prompt_token_count=12, candidates_token_count=4),
                    )

            self.models = Models()

    monkeypatch.setenv("GEMINI_API_KEY", "relay-key")
    monkeypatch.setattr(generate, "_download_image", fake_download)
    monkeypatch.setattr(generate.genai, "Client", FakeClient)
    payload = {
        "model": "gemini-test",
        "image_url": "https://storage.example/target",
        "mime_type": "image/png",
        "prompt": "extract",
        "response_schema": {"type": "OBJECT", "properties": {"vendor_name": {"type": "STRING"}}},
        "example": {
            "image_url": "https://storage.example/example",
            "mime_type": "image/jpeg",
            "expected_output": "reference",
        },
    }

    result = generate._generate(payload)

    assert fetched_urls == ["https://storage.example/example", "https://storage.example/target"]
    assert len(gemini_calls) == 1
    assert gemini_calls[0]["model"] == "gemini-test"
    assert gemini_calls[0]["config"].response_schema == payload["response_schema"]
    assert result == {"data": {"vendor_name": "Acme"}, "input_tokens": 12, "output_tokens": 4}


def test_relay_rejects_non_object_request():
    with pytest.raises(generate.RelayFailure, match="request body must be an object"):
        generate._generate([])


def test_relay_rejects_image_urls_from_untrusted_hosts(monkeypatch):
    monkeypatch.setenv("RELAY_ALLOWED_IMAGE_HOST", "storage.example")

    with pytest.raises(generate.RelayFailure, match="image URL host is not allowed"):
        generate._download_image("https://169.254.169.254/latest/meta-data/")


def _fake_getaddrinfo(*addrs):
    def _resolver(host, port, *args, **kwargs):
        return [(2, 1, 6, "", (addr, port)) for addr in addrs]

    return _resolver


def test_relay_rejects_allowed_host_that_resolves_to_private_ip(monkeypatch):
    # DNS-rebinding defence: even the allowlisted host is rejected if it resolves
    # to a non-public address (e.g. the cloud metadata endpoint), and the fetch
    # must never be attempted.
    monkeypatch.setenv("RELAY_ALLOWED_IMAGE_HOST", "storage.example")
    monkeypatch.setattr(generate.socket, "getaddrinfo", _fake_getaddrinfo("169.254.169.254"))

    def _should_not_run(*args, **kwargs):
        raise AssertionError("pinned fetch must not run for a non-public address")

    monkeypatch.setattr(generate, "_fetch_pinned", _should_not_run)

    with pytest.raises(generate.RelayFailure, match="image URL host is not allowed"):
        generate._download_image("https://storage.example/object.png?sig=abc")


def test_relay_pins_connection_to_validated_public_ip(monkeypatch):
    # Happy path: allowlisted host resolving to a public IP is fetched by
    # connecting to that exact (pinned) address, with the hostname preserved.
    monkeypatch.setenv("RELAY_ALLOWED_IMAGE_HOST", "storage.example")
    monkeypatch.setattr(generate.socket, "getaddrinfo", _fake_getaddrinfo("93.184.216.34"))

    calls = {}

    def _fake_fetch(host, pinned_ip, path):
        calls["host"] = host
        calls["pinned_ip"] = pinned_ip
        calls["path"] = path
        return b"image-bytes"

    monkeypatch.setattr(generate, "_fetch_pinned", _fake_fetch)

    data = generate._download_image("https://storage.example/object.png?sig=abc")
    assert data == b"image-bytes"
    assert calls["host"] == "storage.example"
    assert calls["pinned_ip"] == "93.184.216.34"
    assert calls["path"] == "/object.png?sig=abc"


def test_relay_rejects_requests_without_shared_secret(monkeypatch):
    monkeypatch.setenv("RELAY_SHARED_SECRET", "expected")
    headers = Message()
    headers["Content-Type"] = "application/json"
    headers["Content-Length"] = "2"
    request = _HandlerHarness(headers, b"{}")

    generate.handler.do_POST(request)

    assert request.response_status == 401
    assert json.loads(request.output.getvalue()) == {"error": {"message": "unauthorized"}}


def test_relay_returns_one_extraction_response(monkeypatch):
    monkeypatch.setenv("RELAY_SHARED_SECRET", "expected")
    payload = {"model": "test"}
    headers = Message()
    headers["Content-Type"] = "application/json"
    headers["Content-Length"] = str(len(json.dumps(payload)))
    headers["Authorization"] = "Bearer expected"
    request = _HandlerHarness(headers, json.dumps(payload).encode())

    def fake_generate(body):
        assert body == payload
        return {"data": {"ok": True}}

    monkeypatch.setattr(generate, "_generate", fake_generate)

    generate.handler.do_POST(request)

    assert request.response_status == 200
    assert json.loads(request.output.getvalue()) == {"data": {"ok": True}}
    assert request.response_headers["Cache-Control"] == "no-store"
