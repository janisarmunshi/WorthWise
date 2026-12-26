"""Monthly plan: what each income and expense category is expected to bring in or cost in a month.

A projected figure comes from, first match wins:

1. the person's own figure (``PlanOverride``: a "this month only" figure at exactly that month beats
   the carried figure with the latest ``from_period`` at or before it);
2. the project's recurring entries: every occurrence due in the month, counted from the schedule;
3. the average of the category's actuals over the 3 complete months before the month (fewer when
   the project's books start later), a month with no activity counting as zero.

System projections only use amounts everyone in the organization may see (no hidden split parts).
A month is saved once, when it starts (``ensure_saved``); its ``original_amount`` never changes.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.budget import Budget
from app.models.enums import AccountType, TransactionStatus
from app.models.plan import PlanLine, PlanMonth, PlanOverride
from app.models.project import Project
from app.models.recurring_entry import RecurringEntry
from app.models.transaction import Transaction
from app.services.balances import BalanceView
from app.services.rates import load_rate_book
from app.services.recurrence import occurrence
from app.services.reporting.query import ledger_rows
from app.services.reporting.values import Converter

__all__ = [
    "AVERAGE_MONTHS",
    "PUBLIC_VIEW",
    "Suggestion",
    "average_actuals",
    "category_kinds",
    "ensure_saved",
    "next_period",
    "period_bounds",
    "period_of",
    "recurring_month_amounts",
    "shift_period",
    "suggest",
]

AVERAGE_MONTHS = 3
ZERO = Decimal("0")
#: what everyone in the organization may see: primary amounts only, every project
PUBLIC_VIEW = BalanceView(full_amount_project_ids=frozenset())
CATEGORY_TYPES = {AccountType.income: "income", AccountType.expense: "expense"}


@dataclass(frozen=True)
class Suggestion:
    amount: Decimal
    source: str  # "yours" | "recurring" | "average"


def period_bounds(period: str) -> tuple[date, date]:
    year, month = (int(p) for p in period.split("-"))
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end - timedelta(days=1)


def shift_period(period: str, months: int) -> str:
    year, month = (int(p) for p in period.split("-"))
    total = year * 12 + month - 1 + months
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def next_period(period: str) -> str:
    return shift_period(period, 1)


def period_of(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _occurrences_in(entry, start: date, end: date) -> int:
    """How many of the schedule's dates fall within ``start``..``end`` (from its very first date)."""
    count, index = 0, 0
    while True:
        if entry.max_count is not None and index >= entry.max_count:
            return count
        day = occurrence(entry.start_date, entry.frequency, entry.interval, index)
        if day > end or (entry.end_date is not None and day > entry.end_date):
            return count
        if day >= start:
            count += 1
        index += 1


def recurring_month_amounts(
    entries: Iterable,
    period: str,
    *,
    currency: str,
    rate: Callable[[str, str], Decimal | None],
    kinds: dict[uuid.UUID, str],
) -> tuple[dict[uuid.UUID, Decimal], set[uuid.UUID]]:
    """``(amount per category, categories that cannot be projected from a schedule)``.

    ``kinds`` maps each income/expense category to ``"income"`` or ``"expense"``; other accounts
    are ignored. Amounts are positive on the category's natural side (spending for an expense,
    money in for income). A line without an amount (it changes each time) or in a currency with no
    rate puts its category in the second set, so it falls back to the average.
    """
    found: dict[uuid.UUID, Decimal] = {}
    skipped: set[uuid.UUID] = set()
    start, end = period_bounds(period)
    for entry in entries:
        if not entry.active:
            continue
        times = _occurrences_in(entry, start, end)
        if times == 0:
            continue
        factor = Decimal("1") if entry.currency == currency else rate(entry.currency, currency)
        for line in entry.lines:
            account = uuid.UUID(str(line["account_id"]))
            kind = kinds.get(account)
            if kind is None:
                continue
            if line.get("amount") in (None, "") or factor is None:
                skipped.add(account)
                continue
            natural = "debit" if kind == "expense" else "credit"
            sign = 1 if line["direction"] == natural else -1
            found[account] = found.get(account, ZERO) + sign * Decimal(str(line["amount"])) * times * factor
    for account in skipped:
        found.pop(account, None)
    return found, skipped


async def category_kinds(db: AsyncSession, household_id: uuid.UUID) -> dict[uuid.UUID, str]:
    rows = await db.execute(
        select(Account.id, Account.type).where(
            Account.household_id == household_id, Account.type.in_(list(CATEGORY_TYPES))
        )
    )
    return {account_id: CATEGORY_TYPES[kind] for account_id, kind in rows.all()}


async def _project(db: AsyncSession, household_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    return (
        await db.execute(select(Project).where(Project.id == project_id, Project.household_id == household_id))
    ).scalar_one()


async def actuals(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    project_id: uuid.UUID,
    date_from: date,
    date_to: date,
    view: BalanceView | None,
    currency: str,
) -> tuple[dict[uuid.UUID, Decimal], dict[tuple[str, str], date]]:
    """Posted income/expense movement per category in ``currency`` (positive on the natural side),
    in ``view``'s visible amounts, plus any rates found missing."""
    rows = await ledger_rows(
        db, household_id=household_id, view=view, project_ids=[project_id],
        date_from=date_from, date_to=date_to, account_types=list(CATEGORY_TYPES),
    )
    converter = Converter(book=await load_rate_book(db, household_id), target=currency, mode="convert")
    totals: dict[uuid.UUID, Decimal] = {}
    for row in rows:
        value = converter.movement(row)
        if value is not None:
            totals[row.account_id] = totals.get(row.account_id, ZERO) + value
    return totals, dict(converter.missing)


async def _first_activity(db: AsyncSession, project_id: uuid.UUID) -> date | None:
    return (
        await db.execute(
            select(func.min(Transaction.date)).where(
                Transaction.project_id == project_id, Transaction.status == TransactionStatus.posted
            )
        )
    ).scalar_one_or_none()


async def average_actuals(
    db: AsyncSession, *, household_id: uuid.UUID, project_id: uuid.UUID, period: str
) -> dict[uuid.UUID, Decimal]:
    """Average monthly actual per category over the complete months before ``period``: up to 3, and
    none before the month of the project's first posted entry. Visible-to-everyone amounts only."""
    first = await _first_activity(db, project_id)
    if first is None:
        return {}
    months = [shift_period(period, -n) for n in range(AVERAGE_MONTHS, 0, -1)]
    months = [m for m in months if m >= period_of(first)]
    if not months:
        return {}
    project = await _project(db, household_id, project_id)
    totals, _missing = await actuals(
        db, household_id=household_id, project_id=project_id,
        date_from=period_bounds(months[0])[0], date_to=period_bounds(months[-1])[1],
        view=PUBLIC_VIEW, currency=project.base_currency,
    )
    count = Decimal(len(months))
    return {account: (total / count).quantize(Decimal("0.0001")) for account, total in totals.items() if total}


async def _person_figures(db: AsyncSession, project_id: uuid.UUID, period: str) -> dict[uuid.UUID, Decimal]:
    rows = (
        await db.execute(
            select(PlanOverride).where(PlanOverride.project_id == project_id, PlanOverride.from_period <= period)
        )
    ).scalars().all()
    carried: dict[uuid.UUID, PlanOverride] = {}
    figures: dict[uuid.UUID, Decimal] = {}
    for row in rows:
        if row.only_month:
            if row.from_period == period:
                figures[row.account_id] = row.amount
        elif row.account_id not in carried or row.from_period > carried[row.account_id].from_period:
            carried[row.account_id] = row
    for account, row in carried.items():
        figures.setdefault(account, row.amount)
    return figures


async def suggest(
    db: AsyncSession, *, household_id: uuid.UUID, project_id: uuid.UUID, period: str
) -> dict[uuid.UUID, Suggestion]:
    """The projected figure of every category that has one, and where it came from."""
    project = await _project(db, household_id, project_id)
    kinds = await category_kinds(db, household_id)
    book = await load_rate_book(db, household_id)
    first_day = period_bounds(period)[0]
    entries = (
        await db.execute(select(RecurringEntry).where(RecurringEntry.project_id == project_id))
    ).scalars().all()
    scheduled, _skipped = recurring_month_amounts(
        entries, period, currency=project.base_currency,
        rate=lambda a, b: book.lookup(a, b, first_day), kinds=kinds,
    )
    result: dict[uuid.UUID, Suggestion] = {
        account: Suggestion(amount, "average")
        for account, amount in (await average_actuals(
            db, household_id=household_id, project_id=project_id, period=period
        )).items()
    }
    result.update({account: Suggestion(amount, "recurring") for account, amount in scheduled.items()})
    result.update({
        account: Suggestion(amount, "yours")
        for account, amount in (await _person_figures(db, project_id, period)).items()
    })
    return result


async def _carry_limits(db: AsyncSession, household_id: uuid.UUID, project_id: uuid.UUID | None, period: str) -> None:
    """Copy last month's carry-forward spending limits into ``period`` (once)."""
    previous = shift_period(period, -1)
    scope = Budget.project_id.is_(None) if project_id is None else Budget.project_id == project_id
    carried = (
        await db.execute(
            select(Budget).where(Budget.household_id == household_id, scope,
                                 Budget.period == previous, Budget.carry_forward.is_(True))
        )
    ).scalars().all()
    if not carried:
        return
    existing = set(
        (await db.execute(
            select(Budget.name).where(Budget.household_id == household_id, scope, Budget.period == period)
        )).scalars().all()
    )
    for budget in carried:
        if budget.name not in existing:
            db.add(Budget(
                household_id=household_id, project_id=project_id, name=budget.name, kind=budget.kind,
                currency=budget.currency, period=period, limit_amount=budget.limit_amount,
                notes=budget.notes, carry_forward=True,
            ))


async def ensure_saved(
    db: AsyncSession, *, household_id: uuid.UUID, project_id: uuid.UUID, today: date
) -> PlanMonth | None:
    """Save the plan of ``today``'s month for the project, once; return the saved month."""
    period = period_of(today)
    month_stmt = select(PlanMonth).where(PlanMonth.project_id == project_id, PlanMonth.period == period)
    found = (await db.execute(month_stmt)).scalar_one_or_none()
    if found is not None:
        return found
    claimed = await db.execute(
        insert(PlanMonth)
        .values(id=uuid.uuid4(), household_id=household_id, project_id=project_id, period=period)
        .on_conflict_do_nothing(constraint="uq_plan_month_project_period")
        .returning(PlanMonth.id)
    )
    if claimed.scalar_one_or_none() is None:  # another request saved it first
        return (await db.execute(month_stmt)).scalar_one_or_none()
    for account, suggestion in (await suggest(
        db, household_id=household_id, project_id=project_id, period=period
    )).items():
        db.add(PlanLine(
            household_id=household_id, project_id=project_id, period=period, account_id=account,
            original_amount=suggestion.amount, amount=suggestion.amount, source=suggestion.source,
        ))
    await _carry_limits(db, household_id, project_id, period)
    await db.commit()
    return (await db.execute(month_stmt)).scalar_one()
