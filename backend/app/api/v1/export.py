"""Your data: everything in the books as one JSON file, and the transactions as a CSV for a spreadsheet.

Only owners and admins can export, because it holds every project's full amounts. Vault secrets are
never included, and the household's encryption key is not part of the data.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext, require_household
from app.models.account import Account
from app.models.currency import ExchangeRate
from app.models.household import Household
from app.models.loan import Loan, LoanInstallment
from app.models.payee import Payee
from app.models.project import Project
from app.models.recurring_entry import RecurringEntry
from app.models.transaction import Transaction
from app.models.transaction_template import TransactionTemplate
from app.services.csv_safe import safe_text

router = APIRouter(tags=["export"])


def _gate(ctx: RequestContext) -> None:
    if not (ctx.acting_as or (ctx.member is not None and ctx.member.org_role in ("owner", "admin"))):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only owners and admins can export the data")


def _plain(value: Any) -> Any:
    """JSON-friendly: dates and decimals as text."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _row(obj: Any, *skip: str) -> dict[str, Any]:
    return {c.key: _plain(getattr(obj, c.key)) for c in obj.__mapper__.column_attrs if c.key not in skip}


async def _all(ctx: RequestContext, model: Any, *where: Any):
    return (await ctx.db.execute(select(model).where(model.household_id == ctx.household_id, *where))).scalars().all()


@router.get("/export/data")
async def export_json(ctx: RequestContext = Depends(require_household)) -> Response:
    _gate(ctx)
    household = (await ctx.db.execute(select(Household).where(Household.id == ctx.household_id))).scalar_one()
    txns = (
        await ctx.db.execute(
            select(Transaction).options(selectinload(Transaction.lines)).where(Transaction.household_id == ctx.household_id).order_by(Transaction.date, Transaction.created_at)
        )
    ).scalars().all()
    rates = (await ctx.db.execute(select(ExchangeRate).where(ExchangeRate.household_id == ctx.household_id))).scalars().all()
    installments = await _all(ctx, LoanInstallment)
    body = {
        "exported_at": datetime.now(UTC).isoformat(),
        "format": "worthwise-export-1",
        "household": {"name": household.name, "base_currency": household.base_currency, "fiscal_year_start_month": household.fiscal_year_start_month, "lock_date": _plain(household.lock_date)},
        "projects": [_row(p) for p in await _all(ctx, Project)],
        "accounts": [_row(a) for a in await _all(ctx, Account)],
        "payees": [_row(p) for p in await _all(ctx, Payee)],
        "exchange_rates": [_row(r) for r in rates],
        "transactions": [{**_row(t), "lines": [_row(ln) for ln in t.lines]} for t in txns],
        "templates": [_row(t) for t in await _all(ctx, TransactionTemplate)],
        "recurring_entries": [_row(r) for r in await _all(ctx, RecurringEntry)],
        "loans": [{**_row(loan), "installments": [_row(i) for i in installments if i.loan_id == loan.id]} for loan in await _all(ctx, Loan)],
    }
    import json

    name = f"worthwise-{datetime.now(UTC):%Y%m%d}.json"
    return Response(json.dumps(body, indent=1), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/export/transactions.csv")
async def export_transactions_csv(ctx: RequestContext = Depends(require_household)) -> Response:
    """One row per entry line, so the file adds up in a spreadsheet."""
    _gate(ctx)
    accounts = {a.id: a for a in await _all(ctx, Account)}
    projects = {p.id: p.name for p in await _all(ctx, Project)}
    txns = (
        await ctx.db.execute(
            select(Transaction).options(selectinload(Transaction.lines)).where(Transaction.household_id == ctx.household_id, Transaction.deleted_at.is_(None)).order_by(Transaction.date, Transaction.created_at)
        )
    ).scalars().all()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["date", "project", "status", "currency", "description", "reference", "account_code", "account", "debit", "credit", "memo"])
    for t in txns:
        for ln in t.lines:
            a = accounts.get(ln.account_id)
            w.writerow([
                t.date.isoformat(), safe_text(projects.get(t.project_id, "")), t.status.value, t.currency,
                safe_text(t.description or ""), safe_text(t.reference_no or ""), a.code if a else "", safe_text(a.name if a else ""),
                ln.amount if ln.direction.value == "debit" else "", ln.amount if ln.direction.value == "credit" else "", safe_text(ln.memo or ""),
            ])
    name = f"worthwise-transactions-{datetime.now(UTC):%Y%m%d}.csv"
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})
