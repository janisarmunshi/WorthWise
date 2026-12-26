"""Acceptance check 19: no currency or country is special.

Quoted currency codes and fixed locales may appear only in the currency catalog and in tests.
"""

import re
from pathlib import Path

from app.db.seed import CURRENCY_SEED

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend" / "app"
FRONTEND = ROOT / "frontend" / "src"
CATALOG = BACKEND / "db" / "seed.py"

CODES = {code for code, *_ in CURRENCY_SEED}
QUOTED = re.compile(r"""["'`]([A-Z]{3})["'`]""")
LOCALE = re.compile(r"""["'`][a-z]{2}-[A-Z]{2}["'`]""")


# The public landing page shows fixed, fictional sample books (a Dubai salary, a flat in Pune),
# so it names currencies and locales on purpose. It is marketing, not the app.
LANDING = FRONTEND / "components" / "landing"
# The public articles tell the same kind of fictional stories (a London salary, a house in Accra).
ARTICLES = FRONTEND / "articles"
MARKETING = (LANDING, ARTICLES)


def _sources():
    yield from (p for p in BACKEND.rglob("*.py") if p != CATALOG)
    for pattern in ("*.ts", "*.tsx"):
        yield from (
            p for p in FRONTEND.rglob(pattern)
            if "__tests__" not in p.parts and not any(m in p.parents for m in MARKETING)
        )


def test_no_hardcoded_currency_or_locale():
    found = []
    for path in _sources():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            hits = [c for c in QUOTED.findall(line) if c in CODES] + LOCALE.findall(line)
            if hits:
                found.append(f"{path.relative_to(ROOT)}:{number}: {hits}")
    assert not found, "\n".join(found)


def test_sources_were_actually_scanned():
    assert sum(1 for _ in _sources()) > 80
