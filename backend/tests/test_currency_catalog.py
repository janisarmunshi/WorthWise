"""The currency catalog: complete, unambiguous, and the same in the seed and migration 0009."""

import importlib.util
import re
from pathlib import Path

from app.db.seed import CURRENCY_SEED

MIGRATION = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0009_reports.py"


def _decimals() -> dict[str, int]:
    return {code: decimals for code, _n, _s, decimals in CURRENCY_SEED}


def test_catalog_has_active_iso_codes():
    codes = [code for code, *_ in CURRENCY_SEED]
    assert len(codes) == len(set(codes)) and len(codes) > 150
    assert all(re.fullmatch(r"[A-Z]{3}", c) for c in codes)
    d = _decimals()
    assert (d["GHS"], d["AED"], d["INR"], d["JPY"], d["KWD"]) == (2, 2, 2, 0, 3)


def test_migration_carries_the_same_catalog():
    spec = importlib.util.spec_from_file_location("m0009", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = [ln.split("|", 2) for ln in module.ISO_4217.strip().splitlines()]
    assert [(c, n, int(d)) for c, d, n in rows] == [(c, n, d) for c, n, _s, d in CURRENCY_SEED]
