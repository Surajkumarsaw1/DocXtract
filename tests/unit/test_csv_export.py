import pytest

from app.csv_export import result_to_rows, rows_to_csv

pytestmark = pytest.mark.unit


def test_result_to_rows_flattens_line_items_with_header():
    result = {
        "vendor_name": "Acme",
        "line_items": [{"description": "Widget", "total": 10}, {"description": "Gadget", "total": 20}],
    }
    rows = result_to_rows(result)
    assert len(rows) == 2
    assert rows[0]["vendor_name"] == "Acme"
    assert rows[0]["description"] == "Widget"
    assert rows[1]["description"] == "Gadget"


def test_result_to_rows_no_line_items_yields_one_header_row():
    result = {"vendor_name": "Acme", "line_items": []}
    rows = result_to_rows(result)
    assert rows == [{"vendor_name": "Acme"}]


def test_result_to_rows_custom_table_uses_rows_key_verbatim():
    result = {"rows": [{"a": 1}, {"a": 2}]}
    assert result_to_rows(result) == [{"a": 1}, {"a": 2}]


def test_result_to_rows_reorders_by_field_order_and_appends_extras():
    result = {"b": 2, "a": 1, "c": 3}
    rows = result_to_rows({"rows": [result]}, field_order=["a", "b"])
    assert list(rows[0].keys()) == ["a", "b", "c"]


def test_rows_to_csv_empty_rows_yields_placeholder():
    csv_text = rows_to_csv([])
    assert "result" in csv_text


def test_rows_to_csv_column_order_matches_row_key_order():
    rows = [{"a": 1, "b": 2}]
    csv_text = rows_to_csv(rows)
    header = csv_text.splitlines()[0]
    assert header.split(",") == ["a", "b"]
