"""Snapshot every figure the books show, to compare before and after a storage change.

Run it as a module from ``backend/``::

    python -m scripts.figures_snapshot OUT.json [--time]

For each household and for three views (``full``: unrestricted; ``visible``: primary amounts
only; ``mixed``: full amounts in the household's first project by ``(created_at, id)`` and
primary amounts elsewhere, or primary only when there is no project) it records account
balances, opening amounts, the reporting ledger rows and every account's ledger. Decimals are
written as strings and keys are sorted, so two snapshots of unchanged books are byte-identical.
It only uses read functions whose signatures are stable across the storage change, so the same
script runs on the old and the new code.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import uuid
from contextlib import contextmanager

from sqlalchemy import select

from app.core import db as core_db
from app.core.db import set_rls_context
from app.models.account import Account
from app.models.household import Household
from app.models.project import Project
from app.services.balances import (
    BalanceView,
    compute_account_balances,
    compute_opening_amounts,
)
from app.services.ledger_view import account_ledger
from app.services.opening import find_opening_equity_account
from app.services.reporting.query import ledger_rows

try:  # added by the storage change; absent on the old code
    from app.services.hidden_amounts import attach_key
except ImportError:  # pragma: no cover - depends on the code version
    attach_key = None

def _views(first_project_id: uuid.UUID | None) -> dict[str, BalanceView | None]:
    full_in = frozenset() if first_project_id is None else frozenset({first_project_id})
    return {
        "full": None,
        "visible": BalanceView(project_ids=None, full_amount_project_ids=frozenset()),
        "mixed": BalanceView(project_ids=None, full_amount_project_ids=full_in),
    }


@contextmanager
def _timed(label: str, enabled: bool):
    start = time.perf_counter()
    try:
        yield
    finally:
        if enabled:
            print(f"{label}: {time.perf_counter() - start:.3f}s", file=sys.stderr)


def _s(value) -> str | None:
    return None if value is None else str(value)


def _amounts(mapping) -> dict[str, str]:
    return {str(k): str(v) for k, v in sorted(mapping.items(), key=lambda kv: str(kv[0]))}


async def _households(household_ids):
    """``[(household_id, owner_user_id)]`` read on the system connection (bypasses RLS)."""
    async with core_db.system_session() as s:
        stmt = select(Household.id, Household.owner_user_id).order_by(Household.id)
        if household_ids is not None:
            stmt = stmt.where(Household.id.in_(household_ids))
        return [(r[0], r[1]) for r in (await s.execute(stmt)).all()]


async def _first_project(hid) -> uuid.UUID | None:
    async with core_db.system_session() as s:
        return (await s.execute(
            select(Project.id).where(Project.household_id == hid)
            .order_by(Project.created_at, Project.id).limit(1)
        )).scalar_one_or_none()


async def _household_figures(session, hid, view, timing: bool) -> dict:
    accounts = list((await session.execute(
        select(Account).where(Account.household_id == hid).order_by(Account.id)
    )).scalars())
    project_ids = [
        p for p in (await session.execute(
            select(Project.id).where(Project.household_id == hid).order_by(Project.id)
        )).scalars()
    ]
    out: dict = {}

    with _timed("balances", timing):
        out["balances"] = _amounts(await compute_account_balances(
            session, household_id=hid, accounts=accounts, view=view))

    with _timed("openings", timing):
        equity = await find_opening_equity_account(session, household_id=hid)
        out["openings"] = _amounts(await compute_opening_amounts(
            session, household_id=hid, accounts=accounts,
            equity_account_id=equity.id if equity is not None else None, view=view))

    with _timed("ledger_rows", timing):
        rows = await ledger_rows(
            session, household_id=hid, view=view, project_ids=project_ids)
        out["ledger_rows"] = sorted(
            [str(r.account_id), str(r.project_id), r.currency, r.project_currency,
             r.date.isoformat(), _s(r.project_rate), str(r.amount)]
            for r in rows)

    with _timed("account_ledgers", timing):
        ledgers = {}
        for a in accounts:
            data = await account_ledger(
                session, household_id=hid, account_ids={a.id}, view=view, limit=None)
            if data.total_entries == 0:
                continue
            ledgers[str(a.id)] = {
                "total_entries": data.total_entries,
                "total_debit": _s(data.total_debit),
                "total_credit": _s(data.total_credit),
                "opening_balance": _s(data.opening_balance),
                "closing_balance": _s(data.closing_balance),
                "entries": [
                    [str(e.transaction_id), e.date.isoformat(), str(e.debit), str(e.credit),
                     _s(e.balance)]
                    for e in data.entries
                ],
            }
        out["ledgers"] = ledgers
    return out


async def snapshot(session_factory, household_ids: list[uuid.UUID] | None = None,
                   timing: bool = False) -> dict:
    result: dict = {}
    for hid, owner in await _households(household_ids):
        result[str(hid)] = {}
        for name, view in _views(await _first_project(hid)).items():
            async with session_factory() as session:
                async with session.begin():
                    await set_rls_context(session, household_id=str(hid), user_id=str(owner))
                    if attach_key is not None:
                        await attach_key(session, hid)
                    result[str(hid)][name] = await _household_figures(session, hid, view, timing)
    return result


async def _main(out_path: str, timing: bool) -> None:
    from app.api.deps import SessionFactory

    result = await snapshot(SessionFactory, timing=timing)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, sort_keys=True, indent=1)
        f.write("\n")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--time"]
    if len(args) != 1:
        sys.exit("usage: python -m scripts.figures_snapshot OUT.json [--time]")
    asyncio.run(_main(args[0], "--time" in sys.argv))
