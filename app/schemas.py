import re
from typing import Any

from pydantic import BaseModel, create_model


class LineItem(BaseModel):
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    total: float | None = None


class InvoiceExtraction(BaseModel):
    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    subtotal: float | None = None
    tax: float | None = None
    total_amount: float | None = None
    line_items: list[LineItem] = []


SCHEMAS: dict[str, type[BaseModel]] = {
    "default_invoice_v1": InvoiceExtraction,
}

CUSTOM_SCHEMA_NAME = "custom"


def get_schema(schema_name: str, custom_fields: list[str] | None = None) -> type[BaseModel]:
    if schema_name == CUSTOM_SCHEMA_NAME:
        if not custom_fields:
            raise ValueError("custom_fields is required when schema_name is 'custom'")
        return build_custom_table_schema(custom_fields)

    try:
        return SCHEMAS[schema_name]
    except KeyError:
        raise ValueError(f"Unknown schema_name: {schema_name}")


def _to_field_name(label: str) -> str:
    name = re.sub(r"[^0-9a-zA-Z]+", "_", label.strip()).strip("_").lower()
    return name or "field"


def build_custom_table_schema(field_labels: list[str]) -> type[BaseModel]:
    """Builds a dynamic Pydantic model representing one table row with the
    user-requested columns, all optional strings. The extraction result is a
    list of these rows — matches the shape of a document like a ledger or
    freight bill where each row is one entry under the given column headers.
    """
    seen: dict[str, str] = {}
    for label in field_labels:
        key = _to_field_name(label)
        base_key, i = key, 2
        while key in seen:
            key = f"{base_key}_{i}"
            i += 1
        seen[key] = label

    row_fields: dict[str, Any] = {key: (str | None, None) for key in seen}
    RowModel = create_model("CustomRow", **row_fields)

    table_fields: dict[str, Any] = {"rows": (list[RowModel], [])}
    return create_model("CustomTableExtraction", **table_fields)
