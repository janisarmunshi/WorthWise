"""Reports: net worth, cash flow, spending, calendar.

All figures are in each account's own currency unless ``reporting_currency`` is given, in which
case every amount is converted via ``app.services.fx.convert`` using the rate as of each
transaction's own date (never today's rate) — the same "never drifts" principle as balances.

``project_ids`` filters to a subset of the household's projects (omit for the full consolidated
household view) — WorthWise's core "isolated projects + consolidated view" model applies here too.

Project access (R23): the filter is always clamped to the caller's accessible projects
(``RequestContext.accessible_project_ids``). Omitting it means "every project I can access"; an
empty intersection yields an empty report, never a fallback to all projects. Net worth has no
project dimension, so it is refused to members restricted to a subset of projects.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RequestContext, require_household
from app.models.account import Account
from app.models.enums import AccountType, TransactionStatus
from app.models.transaction import Transaction, TransactionLine
from app.schemas.report import (
    CalendarDay,
    CalendarReport,
    CashFlowBucket,
    CashFlowReport,
    NetWorthAccountSeries,
    NetWorthPoint,
    NetWorthReport,
    SpendingByCategory,
    SpendingReport,
)
from app.services.balances import compute_balances_as_of
from app.services.fx import RateNotFoundError, convert

router = APIRouter(tags=["reports"])


def _project_filter(ctx: RequestContext, project_ids: list[uuid.UUID] | None):
    """WHERE clauses for the requested projects, clamped to the caller's accessible projects."""
    accessible = ctx.accessible_project_ids()
    if accessible is None:  # owner/admin/acting-as: the request's filter as-is
        return (Transaction.project_id.in_(project_ids),) if project_ids else ()
    effective = accessible & set(project_ids) if project_ids else accessible
    # An empty set compiles to a false predicate: an empty report, not "all projects".
    return (Transaction.project_id.in_(effective),)


async def _convert_or_original(
    db: AsyncSession, *, amount: Decimal, currency: str, on_date: date, reporting_currency: str | None, household_id
) -> Decimal:
    if not reporting_currency or currency.upper() == reporting_currency.upper():
        return amount
    try:
        converted, _ = await convert(
            db, amount=amount, base=currency, quote=reporting_currency, on_date=on_date, household_id=household_id
        )
        return converted
    except RateNotFoundError:
        return amount  # fall back to original rather than fail the whole report


@router.get("/reports/net-worth", response_model=NetWorthReport)
async def net_worth_report(
    date_from: date = Query(...),
    date_to: date = Query(...),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    ctx: RequestContext = Depends(require_household),
) -> NetWorthReport:
    if ctx.accessible_project_ids() is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="net worth requires access to all projects",
        )
    accounts_result = await ctx.db.execute(
        select(Account).where(
            Account.household_id == ctx.household_id,
            Account.type.in_([AccountType.asset, AccountType.liability]),
        )
    )
    accounts = list(accounts_result.scalars().all())

    # Sample once per day in the range. project_ids doesn't apply here: account balances are
    # household-wide by design (accounts aren't project-scoped), so net worth is always the full
    # household figure regardless of the project filter — documented via the parameter being
    # accepted but intentionally unused for this endpoint.
    dates: list[date] = []
    d = date_from
    while d <= date_to:
        dates.append(d)
        d += timedelta(days=1)

    trend: list[NetWorthPoint] = []
    series_by_account: dict[uuid.UUID, list[Decimal]] = {a.id: [] for a in accounts}
    for d in dates:
        balances = await compute_balances_as_of(ctx.db, household_id=ctx.household_id, accounts=accounts, as_of=d)
        assets = sum((balances[a.id] for a in accounts if a.type is AccountType.asset), Decimal("0"))
        liabilities = sum((balances[a.id] for a in accounts if a.type is AccountType.liability), Decimal("0"))
        trend.append(NetWorthPoint(date=d, assets=assets, liabilities=liabilities, net_worth=assets - liabilities))
        for a in accounts:
            series_by_account[a.id].append(balances[a.id])

    by_account = [
        NetWorthAccountSeries(account_id=str(a.id), account_name=a.name, points=series_by_account[a.id])
        for a in accounts
    ]
    return NetWorthReport(dates=dates, trend=trend, by_account=by_account)


@router.get("/reports/cash-flow", response_model=CashFlowReport)
async def cash_flow_report(
    date_from: date = Query(...),
    date_to: date = Query(...),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    bucket: str = Query(default="month", pattern="^(day|week|month)$"),
    reporting_currency: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: RequestContext = Depends(require_household),
) -> CashFlowReport:
    stmt = (
        select(Transaction.date, Account.type, TransactionLine.amount, Transaction.currency)
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .where(
            Transaction.household_id == ctx.household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            Transaction.date >= date_from,
            Transaction.date <= date_to,
            Account.type.in_([AccountType.income, AccountType.expense]),
            *_project_filter(ctx, project_ids),
        )
    )
    rows = (await ctx.db.execute(stmt)).all()

    def bucket_key(d: date) -> str:
        if bucket == "day":
            return d.isoformat()
        if bucket == "week":
            iso = d.isocalendar()
            return f"{iso.year}-W{iso.week:02d}"
        return f"{d.year}-{d.month:02d}"

    totals: dict[str, dict[str, Decimal]] = {}
    for txn_date, acc_type, amount, currency in rows:
        amount = await _convert_or_original(
            ctx.db,
            amount=amount,
            currency=currency,
            on_date=txn_date,
            reporting_currency=reporting_currency,
            household_id=ctx.household_id,
        )
        key = bucket_key(txn_date)
        slot = totals.setdefault(key, {"income": Decimal("0"), "expense": Decimal("0")})
        if acc_type is AccountType.income:
            slot["income"] += amount
        else:
            slot["expense"] += amount

    buckets = [
        CashFlowBucket(period=k, income=v["income"], expense=v["expense"]) for k, v in sorted(totals.items())
    ]
    return CashFlowReport(buckets=buckets)


@router.get("/reports/spending", response_model=SpendingReport)
async def spending_report(
    date_from: date = Query(...),
    date_to: date = Query(...),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    reporting_currency: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: RequestContext = Depends(require_household),
) -> SpendingReport:
    # Per-row currency is needed to convert before summing, so this can't be a single grouped SUM
    # when reporting_currency is set — fetch the raw rows and aggregate in Python in that case.
    stmt = (
        select(
            Account.id,
            Account.code,
            Account.name,
            TransactionLine.amount,
            Transaction.date,
            Transaction.currency,
        )
        .join(TransactionLine, TransactionLine.account_id == Account.id)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(
            Transaction.household_id == ctx.household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            Transaction.date >= date_from,
            Transaction.date <= date_to,
            Account.type == AccountType.expense,
            *_project_filter(ctx, project_ids),
        )
    )
    rows = (await ctx.db.execute(stmt)).all()

    totals: dict[uuid.UUID, dict] = {}
    for aid, code, name, amount, txn_date, currency in rows:
        amount = await _convert_or_original(
            ctx.db,
            amount=amount,
            currency=currency,
            on_date=txn_date,
            reporting_currency=reporting_currency,
            household_id=ctx.household_id,
        )
        slot = totals.setdefault(aid, {"code": code, "name": name, "amount": Decimal("0")})
        slot["amount"] += amount

    categories = sorted(
        (
            SpendingByCategory(account_id=str(aid), account_code=v["code"], account_name=v["name"], amount=v["amount"])
            for aid, v in totals.items()
        ),
        key=lambda c: c.amount,
        reverse=True,
    )
    total = sum((c.amount for c in categories), Decimal("0"))
    return SpendingReport(categories=categories, total=total)


@router.get("/reports/calendar", response_model=CalendarReport)
async def calendar_report(
    month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    project_ids: list[uuid.UUID] | None = Query(default=None),
    ctx: RequestContext = Depends(require_household),
) -> CalendarReport:
    year, mo = (int(p) for p in month.split("-"))
    days_in_month = calendar.monthrange(year, mo)[1]
    date_from, date_to = date(year, mo, 1), date(year, mo, days_in_month)

    stmt = (
        select(Transaction.date, Account.type, TransactionLine.amount)
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .where(
            Transaction.household_id == ctx.household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            Transaction.date >= date_from,
            Transaction.date <= date_to,
            Account.type.in_([AccountType.income, AccountType.expense]),
            *_project_filter(ctx, project_ids),
        )
    )
    rows = (await ctx.db.execute(stmt)).all()

    by_day: dict[date, dict[str, Decimal]] = {}
    for txn_date, acc_type, amount in rows:
        slot = by_day.setdefault(txn_date, {"income": Decimal("0"), "expense": Decimal("0")})
        if acc_type is AccountType.income:
            slot["income"] += amount
        else:
            slot["expense"] += amount

    days = [
        CalendarDay(date=d, income=by_day.get(d, {}).get("income", Decimal("0")), expense=by_day.get(d, {}).get("expense", Decimal("0")))
        for d in (date(year, mo, day) for day in range(1, days_in_month + 1))
    ]
    return CalendarReport(days=days)
