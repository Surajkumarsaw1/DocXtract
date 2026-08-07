import polars as pl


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
    non_empty_rows = [row for row in rows if row] or [{"result": None}]
    df = pl.DataFrame(non_empty_rows, infer_schema_length=None)
    return df.write_csv()
