import polars as pl

from app.schemas import BILL_COLUMN_NAMES, ITEM_COLUMN_NAMES

_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_cell(value):
    """Neutralizes CSV/formula injection: spreadsheet apps (Excel, Sheets,
    LibreOffice) evaluate cells starting with =, +, -, @ (or leading
    tab/CR) as formulas. Extracted values originate from user-uploaded
    document images, so they're attacker-influenced and must be defused
    before reaching a CSV a human will later open.

    Ordering dependency: app/cleaning.py's clean_result() runs .strip() on
    every string *before* this ever sees it (tasks.py cleans, then stores,
    then this runs at export time) — that's required for this startswith
    check to work, since it exposes a trigger char that leading whitespace
    would otherwise hide from index 0. If cleaning is ever moved to run
    after export instead of before, this check must be revisited.

    Handles dict/list defensively even though result_to_rows always
    flattens nested line_items/rows first (so no known code path reaches
    here with one currently) — a future schema field that returns an
    unflattened structure would otherwise bypass sanitization silently.
    """
    if isinstance(value, str):
        if value.startswith(_FORMULA_TRIGGER_CHARS):
            return "'" + value
        return value
    if isinstance(value, dict):
        return {k: _sanitize_cell(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_cell(v) for v in value]
    return value


def _sanitize_row(row: dict) -> dict:
    return {k: _sanitize_cell(v) for k, v in row.items()}


def result_to_rows(result: dict, field_order: list[str] | None = None) -> list[dict]:
    """Flattens one extraction result into a list of flat dict rows, so both
    result shapes (the fixed invoice schema and the dynamic custom-fields
    table) end up as the same kind of tabular data for CSV export.

    field_order (from app.schemas.get_field_order) reorders each row's keys
    to match the user's requested field order / the fixed schema's declared
    order — the raw result's own key order isn't reliable, since Gemini's
    response_schema constrains field names, not JSON emission order
    (observed: inconsistent column order for custom-field jobs). Any key not
    in field_order is appended at the end rather than dropped.
    """
    if isinstance(result.get("rows"), list):
        rows = [dict(row) for row in result["rows"]] or [{}]
    else:
        line_items = result.get("line_items") or [{}]
        header = {BILL_COLUMN_NAMES.get(k, k): v for k, v in result.items() if k != "line_items"}
        rows = [
            {**header, **{ITEM_COLUMN_NAMES.get(k, f"item_{k}"): v for k, v in item.items()}}
            for item in line_items
        ]

    if field_order:
        rows = [_reorder_row(row, field_order) for row in rows]
    return rows


def _reorder_row(row: dict, field_order: list[str]) -> dict:
    ordered = {key: row[key] for key in field_order if key in row}
    remaining = {key: value for key, value in row.items() if key not in ordered}
    return {**ordered, **remaining}


def rows_to_csv(rows: list[dict]) -> str:
    non_empty_rows = [_sanitize_row(row) for row in rows if row] or [{"result": None}]
    df = pl.DataFrame(non_empty_rows, infer_schema_length=None)
    return df.write_csv()
