"""Regression test for docs/reviews/security-review.md finding 7: locks in the
clean_result -> result_to_rows -> rows_to_csv ordering dependency that CSV
formula-injection sanitization relies on (cleaning's .strip() must run
before sanitization sees the value).
"""

import pytest

from app.cleaning import clean_result
from app.csv_export import result_to_rows, rows_to_csv

pytestmark = pytest.mark.unit

PAYLOADS = [
    "=SUM(1+1)",
    "+CMD|'/c calc'!A0",
    "-2+3",
    "@SUM(A1)",
    "  =SUM(1+1)",  # leading whitespace stripped by clean_result first
]


def test_formula_payloads_are_neutralized_through_full_pipeline():
    for payload in PAYLOADS:
        result = {"vendor_name": payload, "line_items": []}
        cleaned = clean_result(result)
        rows = result_to_rows(cleaned)
        csv_text = rows_to_csv(rows)
        assert "'" + payload.strip() in csv_text
        assert not csv_text.split("\n")[1].startswith(("=", "+", "-", "@"))


def test_nested_dict_and_list_values_are_sanitized():
    from app.csv_export import _sanitize_cell

    assert _sanitize_cell({"detail": "=SUM(A1)"}) == {"detail": "'=SUM(A1)"}
    assert _sanitize_cell(["+1", "safe"]) == ["'+1", "safe"]


def test_normal_values_pass_through_unchanged():
    result = {"vendor_name": "Acme Corp", "line_items": []}
    cleaned = clean_result(result)
    rows = result_to_rows(cleaned)
    csv_text = rows_to_csv(rows)
    assert "Acme Corp" in csv_text
