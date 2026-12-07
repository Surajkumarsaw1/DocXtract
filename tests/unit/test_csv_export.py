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
    assert rows[0]["item_description"] == "Widget"
    assert rows[0]["item_amount"] == 10
    assert rows[1]["item_description"] == "Gadget"


def test_result_to_rows_labels_bill_totals_and_orders_columns():
    from app.schemas import get_field_order

    result = {
        "total_amount": 30, "subtotal": 25, "tax": 5, "vendor_name": "Acme",
        "line_items": [{"total": 10, "quantity": 1, "unit_price": 10, "description": "Widget"}],
    }
    rows = result_to_rows(result, get_field_order("default_invoice_v1"))
    assert list(rows[0]) == [
        "vendor_name", "item_description", "item_quantity", "item_unit_price", "item_amount",
        "bill_subtotal", "bill_tax", "bill_total",
    ]
    assert rows[0]["bill_total"] == 30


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
