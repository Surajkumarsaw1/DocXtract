import pytest

from app.cleaning import clean_result

pytestmark = pytest.mark.unit


def test_collapses_internal_whitespace_and_strips():
    result = clean_result({"vendor_name": "  Acme   Corp  "})
    assert result["vendor_name"] == "Acme Corp"


def test_empty_string_becomes_none():
    result = clean_result({"invoice_number": ""})
    assert result["invoice_number"] is None


def test_whitespace_only_string_becomes_none():
    result = clean_result({"invoice_number": "   "})
    assert result["invoice_number"] is None


def test_recurses_into_nested_line_items():
    result = clean_result({"line_items": [{"description": "  Widget  "}]})
    assert result["line_items"][0]["description"] == "Widget"


def test_non_string_values_pass_through_unchanged():
    result = clean_result({"total_amount": 42.5, "tax": None})
    assert result["total_amount"] == 42.5
    assert result["tax"] is None
