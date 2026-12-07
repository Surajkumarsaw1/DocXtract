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


def get_field_order(schema_name: str, custom_fields: list[str] | None = None) -> list[str]:
    """Returns the canonical column order for a job's result, independent of
    whatever key order Gemini's JSON output happens to arrive in — the
    response_schema constrains field *names*, not emission order, so relying
    on Object.keys()/dict iteration order on the raw result is unreliable
    (observed in practice: inconsistent column order for custom-field jobs).
    """
    if schema_name == CUSTOM_SCHEMA_NAME:
        if not custom_fields:
            return []
        return _custom_field_keys(custom_fields)

    schema = SCHEMAS.get(schema_name)
    if schema is None:
        return []
    fields = [name for name in schema.model_fields if name != "line_items"]
    if "line_items" not in schema.model_fields:
        return fields
    # Flattened column order (see flatten_column): who/when, then the item,
    # then the bill totals that repeat on every item row.
    identity = [name for name in fields if name not in BILL_COLUMN_NAMES]
    totals = [BILL_COLUMN_NAMES[name] for name in fields if name in BILL_COLUMN_NAMES]
    return identity + list(ITEM_COLUMN_NAMES.values()) + totals


# A bill with line items is flattened to one row per item, so bill-level
# figures repeat on every row. These names say which level each column is,
# so a line's amount isn't mistaken for the bill total (or summed 4x).
BILL_COLUMN_NAMES = {"subtotal": "bill_subtotal", "tax": "bill_tax", "total_amount": "bill_total"}
ITEM_COLUMN_NAMES = {
    "description": "item_description",
    "quantity": "item_quantity",
    "unit_price": "item_unit_price",
    "total": "item_amount",
}


def _custom_field_keys(field_labels: list[str]) -> list[str]:
    """Same sanitize-and-dedupe logic as build_custom_table_schema, factored
    out so the field order can be derived without re-building the Pydantic
    model or reaching into its internals.
    """
    seen: dict[str, str] = {}
    for label in field_labels:
        key = _to_field_name(label)
        base_key, i = key, 2
        while key in seen:
            key = f"{base_key}_{i}"
            i += 1
        seen[key] = label
    return list(seen.keys())


def _to_field_name(label: str) -> str:
    name = re.sub(r"[^0-9a-zA-Z]+", "_", label.strip()).strip("_").lower()
    return name or "field"


def build_custom_table_schema(field_labels: list[str]) -> type[BaseModel]:
    """Builds a dynamic Pydantic model representing one table row with the
    user-requested columns, all optional strings. The extraction result is a
    list of these rows — matches the shape of a document like a ledger or
    freight bill where each row is one entry under the given column headers.
    """
    keys = _custom_field_keys(field_labels)
    row_fields: dict[str, Any] = {key: (str | None, None) for key in keys}
    RowModel = create_model("CustomRow", **row_fields)

    table_fields: dict[str, Any] = {"rows": (list[RowModel], [])}
    return create_model("CustomTableExtraction", **table_fields)
