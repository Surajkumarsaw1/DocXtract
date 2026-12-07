import pytest

from app.schemas import (
    CUSTOM_SCHEMA_NAME,
    InvoiceExtraction,
    build_custom_table_schema,
    get_field_order,
    get_schema,
)

pytestmark = pytest.mark.unit


def test_get_schema_default_invoice():
    assert get_schema("default_invoice_v1") is InvoiceExtraction


def test_get_schema_unknown_raises():
    with pytest.raises(ValueError):
        get_schema("nonexistent_schema")


def test_get_schema_custom_requires_fields():
    with pytest.raises(ValueError):
        get_schema(CUSTOM_SCHEMA_NAME, custom_fields=None)


def test_custom_schema_field_names_are_sanitized():
    schema = build_custom_table_schema(["Vehicle No.", "Total Amount"])
    row_model = schema.model_fields["rows"].annotation.__args__[0]
    assert "vehicle_no" in row_model.model_fields
    assert "total_amount" in row_model.model_fields


def test_custom_schema_dedupes_colliding_field_names():
    schema = build_custom_table_schema(["Total", "Total!"])
    row_model = schema.model_fields["rows"].annotation.__args__[0]
    assert "total" in row_model.model_fields
    assert "total_2" in row_model.model_fields


def test_field_order_default_invoice_excludes_line_items():
    order = get_field_order("default_invoice_v1")
    assert "line_items" not in order
    assert order[0] == "vendor_name"
    assert order == [
        "vendor_name", "invoice_number", "invoice_date", "due_date", "currency",
        "item_description", "item_quantity", "item_unit_price", "item_amount",
        "bill_subtotal", "bill_tax", "bill_total",
    ]


def test_field_order_custom_matches_sanitized_keys():
    order = get_field_order(CUSTOM_SCHEMA_NAME, ["Vehicle No.", "Total"])
    assert order == ["vehicle_no", "total"]


def test_field_order_unknown_schema_returns_empty():
    assert get_field_order("nonexistent_schema") == []
