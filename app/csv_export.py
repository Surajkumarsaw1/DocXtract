import polars as pl

_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_cell(value):
    """Neutralizes CSV/formula injection: spreadsheet apps (Excel, Sheets,
    LibreOffice) evaluate cells starting with =, +, -, @ (or leading
    tab/CR) as formulas. Extracted values originate from user-uploaded
    document images, so they're attacker-influenced and must be defused
    before reaching a CSV a human will later open.
    """
    if isinstance(value, str) and value.startswith(_FORMULA_TRIGGER_CHARS):
        return "'" + value
    return value


def _sanitize_row(row: dict) -> dict:
    return {k: _sanitize_cell(v) for k, v in row.items()}


def result_to_rows(result: dict) -> list[dict]:
    """Flattens one extraction result into a list of flat dict rows, so both
    result shapes (the fixed invoice schema and the dynamic custom-fields
    table) end up as the same kind of tabular data for CSV export.
    """
    if isinstance(result.get("rows"), list):
        return [dict(row) for row in result["rows"]] or [{}]

    line_items = result.get("line_items") or [{}]
    header = {k: v for k, v in result.items() if k != "line_items"}
    return [{**header, **item} for item in line_items]


def rows_to_csv(rows: list[dict]) -> str:
    non_empty_rows = [_sanitize_row(row) for row in rows if row] or [{"result": None}]
    df = pl.DataFrame(non_empty_rows, infer_schema_length=None)
    return df.write_csv()
