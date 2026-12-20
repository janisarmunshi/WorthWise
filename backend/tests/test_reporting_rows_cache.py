"""``ReportContext.rows`` reads the ledger once per set of arguments and applies the part after the
cache, so the three runs of a split report share one read. Pure (``ledger_rows`` is faked)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.models.enums import AccountType
from app.services.balances import BalanceView
from app.services.reporting import context as context_module
from app.services.reporting.context import ReportContext, ReportParams
from app.services.reporting.values import Converter, LedgerRow

D = Decimal
PROJECT = uuid.uuid4()


def _context(view: BalanceView) -> ReportContext:
    return ReportContext(
        ctx=SimpleNamespace(db=None, household_id=uuid.uuid4()),  # type: ignore[arg-type]
        params=ReportParams(date_to=date(2026, 12, 31)),
        view=view,
        restricted=False,
        projects=[SimpleNamespace(id=PROJECT)],  # type: ignore[list-item]
        accounts=[],
        converter=Converter(book=None, target="INR", mode="convert"),  # type: ignore[arg-type]
        currency="INR",
        fiscal_start=1,
        org_name="Org",
    )


def _fake_ledger(calls: list[dict]):
    async def ledger_rows(db, **kwargs):
        calls.append(kwargs)
        return [LedgerRow(account_id=uuid.uuid4(), project_id=PROJECT, currency="INR",
                          project_currency="INR", date=date(2026, 3, 1), project_rate=None,
                          amount=D(100), secondary=D(30))]

    return ledger_rows


async def test_rows_reads_once_per_argument_key_and_applies_the_part_after(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(context_module, "ledger_rows", _fake_ledger(calls))
    rc = _context(BalanceView(frozenset({PROJECT}), frozenset()))

    seen = {}
    for part in ("primary", "secondary", "total"):
        rc.part = part
        rows = await rc.rows(account_types=[AccountType.income])
        seen[part] = [(r.amount, r.secondary) for r in rows]
    assert len(calls) == 1
    assert seen == {"primary": [(D(70), D(0))], "secondary": [(D(30), D(30))],
                    "total": [(D(100), D(30))]}

    await rc.rows(account_types=[AccountType.income])
    assert len(calls) == 1
    await rc.rows(account_types=[AccountType.expense])
    await rc.rows(date_to=date(2026, 6, 30), account_types=[AccountType.income])
    assert len(calls) == 3


async def test_rows_keys_on_the_view_itself_not_its_identity(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(context_module, "ledger_rows", _fake_ledger(calls))
    rc = _context(BalanceView(frozenset({PROJECT}), frozenset()))

    await rc.rows()
    await rc.rows(view=BalanceView(frozenset({PROJECT}), frozenset()))  # equal, not the same object
    assert len(calls) == 1
    await rc.rows(view=BalanceView(frozenset({PROJECT}), frozenset({PROJECT})))
    assert len(calls) == 2
