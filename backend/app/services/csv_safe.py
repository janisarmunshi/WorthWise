"""Neutralising spreadsheet formulas in user text (CSV / Excel injection)."""

from __future__ import annotations

_FORMULA_STARTS = ("=", "+", "-", "@", chr(9), chr(13))


def safe_text(value: str) -> str:
    return "'" + value if value[:1] in _FORMULA_STARTS else value
