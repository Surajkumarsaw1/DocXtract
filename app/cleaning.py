"""Minimal post-extraction normalization, applied before a result is stored.

Deliberately narrow scope — see data-pipeline-checklist.md for what this does
NOT do (date/currency normalization, cross-field consistency checks,
confidence signals). Those need format/locale decisions this stage shouldn't
guess at silently; this stage only fixes normalization issues that have one
unambiguous right answer.
"""

import re

_WHITESPACE_RE = re.compile(r"\s+")


def _clean_string(value: str) -> str | None:
    collapsed = _WHITESPACE_RE.sub(" ", value).strip()
    return collapsed or None


def _clean_value(value):
    if isinstance(value, str):
        return _clean_string(value)
    if isinstance(value, dict):
        return clean_result(value)
    if isinstance(value, list):
        return [_clean_value(item) for item in value]
    return value


def clean_result(data: dict) -> dict:
    """Trims/collapses whitespace on every string field (recursively, so it
    covers nested line_items/rows) and normalizes empty strings to null —
    Gemini occasionally returns "" instead of omitting a field, and an empty
    string vs. a genuinely absent value should look the same downstream.
    """
    return {key: _clean_value(value) for key, value in data.items()}
