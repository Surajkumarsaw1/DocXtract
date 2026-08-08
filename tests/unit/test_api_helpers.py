import uuid

import pytest

from app.api import _allowed_file, _owner_token_from_request, _parse_fields

pytestmark = pytest.mark.unit


def test_allowed_file_accepts_known_extensions():
    assert _allowed_file("invoice.png")
    assert _allowed_file("invoice.JPG")


def test_allowed_file_rejects_unknown_or_missing_extension():
    assert not _allowed_file("invoice.pdf")
    assert not _allowed_file("invoice")


def test_parse_fields_splits_on_comma_tab_newline():
    assert _parse_fields("a, b\tc\nd") == ["a", "b", "c", "d"]


def test_parse_fields_drops_blank_entries():
    assert _parse_fields("a,, ,b") == ["a", "b"]


def test_owner_token_from_header(app):
    token = uuid.uuid4()
    with app.test_request_context(headers={"X-Owner-Token": str(token)}):
        assert _owner_token_from_request() == token


def test_owner_token_from_query_param(app):
    token = uuid.uuid4()
    with app.test_request_context(f"/?owner_token={token}"):
        assert _owner_token_from_request() == token


def test_owner_token_missing_returns_none(app):
    with app.test_request_context("/"):
        assert _owner_token_from_request() is None


def test_owner_token_malformed_returns_none(app):
    with app.test_request_context(headers={"X-Owner-Token": "not-a-uuid"}):
        assert _owner_token_from_request() is None
