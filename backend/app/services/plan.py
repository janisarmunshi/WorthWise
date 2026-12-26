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
    db: AsyncSession, *, household_id: uuid.UUID, project_id: uuid.UUID, period: str,
    today: date | None = None,
) -> dict[uuid.UUID, Decimal]:
    """Average monthly actual per category over up to 3 complete months before ``period`` — for a
    month further ahead, the latest 3 complete as of ``today`` — and none before the month of the
    project's first posted entry. Visible-to-everyone amounts only."""
    first = await _first_activity(db, project_id)
    if first is None:
        return {}
    last = min(shift_period(period, -1), shift_period(period_of(today or date.today()), -1))
    months = [shift_period(last, -n) for n in range(AVERAGE_MONTHS - 1, -1, -1)]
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
    db: AsyncSession, *, household_id: uuid.UUID, project_id: uuid.UUID, period: str,
    today: date | None = None,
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
            db, household_id=household_id, project_id=project_id, period=period, today=today
        )).items()
    }
    result.update({account: Suggestion(amount, "recurring") for account, amount in scheduled.items()})
    result.update({
        account: Suggestion(amount, "yours")
        for account, amount in (await _person_figures(db, project_id, period)).items()
    })
    # an archived category keeps the rows it already has, but gets no new projections
    archived = set((await db.execute(
        select(Account.id).where(Account.household_id == household_id, Account.is_active.is_(False))
    )).scalars().all())
    return {account: s for account, s in result.items() if account not in archived}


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
        db, household_id=household_id, project_id=project_id, period=period, today=today
    )).items():
        db.add(PlanLine(
            household_id=household_id, project_id=project_id, period=period, account_id=account,
            original_amount=suggestion.amount, amount=suggestion.amount, source=suggestion.source,
        ))
    await _carry_limits(db, household_id, project_id, period)
    await db.flush()  # the caller's transaction commits (a request, or the worker)
    return (await db.execute(month_stmt)).scalar_one()


# --- reading and editing a project's month (request side) ------------------------------------

ENDED = "This month has ended; its plan is read only"


def _difference(kind: str, projected: Decimal | None, actual: Decimal) -> Decimal | None:
    if projected is None:
        return None
    return projected - actual if kind == "expense" else actual - projected


def _figures(kind: str, original: Decimal | None, projected: Decimal | None, actual: Decimal):
    from app.schemas.plan import Figures

    return Figures(original=original, projected=projected, actual=actual,
                   difference=_difference(kind, projected, actual))


def _missing_list(missing: dict[tuple[str, str], date]):
    from app.schemas.report import MissingRate

    return [MissingRate(from_currency=a, to_currency=b, on_date=on) for (a, b), on in sorted(missing.items())]


async def _limit(ctx, project_id: uuid.UUID, period: str, view):
    from app.schemas.plan import PlanLimit
    from app.services.budgets import MissingRates, compute_budget_spend

    budget = (
        await ctx.db.execute(
            select(Budget).where(Budget.household_id == ctx.household_id, Budget.project_id == project_id,
                                 Budget.period == period).order_by(Budget.created_at)
        )
    ).scalars().first()
    if budget is None:
        return None
    try:
        spent = await compute_budget_spend(ctx.db, household_id=ctx.household_id, project_id=project_id,
                                           period=period, view=view, currency=budget.currency)
    except MissingRates:
        spent = None
    return PlanLimit(budget_id=budget.id, amount=budget.limit_amount, carry_forward=budget.carry_forward, spent=spent)


async def plan_view(ctx, project_id: uuid.UUID, period: str, *, today: date | None = None):
    """A project's month as the caller may see it; saves the current month first."""
    from app.schemas.plan import NetFigures, PlanRead, PlanRowRead, PlanTotals

    today = today or date.today()
    current = period_of(today)
    db, household_id = ctx.db, ctx.household_id
    project = await _project(db, household_id, project_id)
    if period == current:
        await ensure_saved(db, household_id=household_id, project_id=project_id, today=today)
    saved = {
        line.account_id: line
        for line in (await db.execute(
            select(PlanLine).where(PlanLine.project_id == project_id, PlanLine.period == period)
        )).scalars().all()
    }
    is_saved = bool(saved) or (await db.execute(
        select(PlanMonth.id).where(PlanMonth.project_id == project_id, PlanMonth.period == period)
    )).scalar_one_or_none() is not None
    if is_saved:
        state = "saved"
    elif period > current:
        state = "estimate"
    else:
        state = "actual_only"
    estimates = (
        await suggest(db, household_id=household_id, project_id=project_id, period=period, today=today)
        if state == "estimate" else {}
    )
    start, end = period_bounds(period)
    view = await ctx.balance_view()
    actual, missing = await actuals(db, household_id=household_id, project_id=project_id, date_from=start,
                                    date_to=end, view=view, currency=project.base_currency)
    kinds = await category_kinds(db, household_id)
    archived = set((await db.execute(
        select(Account.id).where(Account.household_id == household_id, Account.is_active.is_(False))
    )).scalars().all())

    rows: list[PlanRowRead] = []
    sums = {k: {"original": ZERO, "projected": ZERO, "actual": ZERO} for k in ("income", "expense")}
    for account in sorted(set(saved) | set(estimates) | set(actual), key=str):
        kind = kinds.get(account)
        if kind is None:
            continue
        line, guess, got = saved.get(account), estimates.get(account), actual.get(account, ZERO)
        if line is not None:
            original, projected, source, edited = line.original_amount, line.amount, line.source, line.edited
        elif guess is not None:
            original, projected, source, edited = None, guess.amount, guess.source, False
        elif state == "actual_only":
            original, projected, source, edited = None, None, "none", False
        else:  # nothing expected for it this month
            original, projected, source, edited = (ZERO if state == "saved" else None), ZERO, "none", False
        if not projected and not got and not original:
            continue
        rows.append(PlanRowRead(
            account_id=account, kind=kind, original=original, projected=projected, source=source,
            edited=edited, actual=got, difference=_difference(kind, projected, got),
            archived=account in archived,
        ))
        sums[kind]["original"] += original or ZERO
        sums[kind]["projected"] += projected or ZERO
        sums[kind]["actual"] += got
    has_original = state == "saved"
    has_projection = state != "actual_only"

    def total(kind: str):
        s = sums[kind]
        return _figures(kind, s["original"] if has_original else None,
                        s["projected"] if has_projection else None, s["actual"])

    def net(key: str) -> Decimal:
        return sums["income"][key] - sums["expense"][key]

    since = (await db.execute(
        select(func.min(PlanMonth.period)).where(PlanMonth.project_id == project_id)
    )).scalar_one_or_none()
    return PlanRead(
        project_id=project_id, period=period, currency=project.base_currency, state=state, rows=rows,
        totals=PlanTotals(income=total("income"), spending=total("expense")),
        net=NetFigures(original=net("original") if has_original else None,
                       projected=net("projected") if has_projection else None, actual=net("actual")),
        limit=await _limit(ctx, project_id, period, view),
        missing_rates=_missing_list(missing), planning_since=since,
    )


def _refuse_ended(period: str, today: date) -> None:
    from fastapi import HTTPException

    if period < period_of(today):
        raise HTTPException(status_code=409, detail=ENDED)


async def _check_category(ctx, account_id: uuid.UUID) -> None:
    from fastapi import HTTPException

    if account_id not in await category_kinds(ctx.db, ctx.household_id):
        raise HTTPException(status_code=400, detail="Choose an income or spending category")


async def _upsert_override(ctx, project_id, account_id, from_period, amount, only_month) -> None:
    await ctx.db.execute(
        insert(PlanOverride)
        .values(id=uuid.uuid4(), household_id=ctx.household_id, project_id=project_id, account_id=account_id,
                from_period=from_period, amount=amount, only_month=only_month)
        .on_conflict_do_update(constraint="uq_plan_override", set_={"amount": amount})
    )


async def set_figure(ctx, project_id, account_id, period: str, amount: Decimal, this_month_only: bool,
                     *, today: date | None = None) -> None:
    """A person's figure: the current month's saved line (and later months unless this month only),
    or a future month's figure from that month on (or only that month)."""
    today = today or date.today()
    _refuse_ended(period, today)
    await _check_category(ctx, account_id)
    if period == period_of(today):
        await ensure_saved(ctx.db, household_id=ctx.household_id, project_id=project_id, today=today)
        line = (await ctx.db.execute(select(PlanLine).where(
            PlanLine.project_id == project_id, PlanLine.period == period, PlanLine.account_id == account_id
        ))).scalar_one_or_none()
        if line is None:  # a category added to the month: it had no projection, so its original is 0
            ctx.db.add(PlanLine(household_id=ctx.household_id, project_id=project_id, period=period,
                                account_id=account_id, original_amount=ZERO, amount=amount, source="yours",
                                edited=True))
        else:
            line.amount, line.source, line.edited = amount, "yours", True
        if not this_month_only:
            await _upsert_override(ctx, project_id, account_id, next_period(period), amount, False)
    else:
        await _upsert_override(ctx, project_id, account_id, period, amount, this_month_only)
    await ctx.db.flush()


async def use_suggestion(ctx, project_id, account_id, period: str, *, today: date | None = None) -> None:
    """Drop the person's figures for the category from ``period`` on; the current month's line goes
    back to a fresh suggestion (its original stays)."""
    today = today or date.today()
    _refuse_ended(period, today)
    from sqlalchemy import delete

    current = period_of(today)
    mine = (PlanOverride.project_id == project_id, PlanOverride.account_id == account_id)
    # a figure carried from an earlier month keeps applying to the months before ``period``
    for carried in (await ctx.db.execute(select(PlanOverride).where(
        *mine, PlanOverride.only_month.is_(False), PlanOverride.from_period < period
    ))).scalars().all():
        month = max(carried.from_period, next_period(current))
        while month < period:
            await ctx.db.execute(
                insert(PlanOverride)
                .values(id=uuid.uuid4(), household_id=ctx.household_id, project_id=project_id,
                        account_id=account_id, from_period=month, amount=carried.amount, only_month=True)
                .on_conflict_do_nothing(constraint="uq_plan_override")
            )
            month = next_period(month)
        await ctx.db.delete(carried)
    await ctx.db.execute(delete(PlanOverride).where(*mine, PlanOverride.from_period >= period))
    if period == period_of(today):
        line = (await ctx.db.execute(select(PlanLine).where(
            PlanLine.project_id == project_id, PlanLine.period == period, PlanLine.account_id == account_id
        ))).scalar_one_or_none()
        if line is not None:
            fresh = (await suggest(ctx.db, household_id=ctx.household_id, project_id=project_id,
                                   period=period, today=today)).get(account_id)
            line.amount = fresh.amount if fresh else ZERO
            line.source = fresh.source if fresh else "none"
            line.edited = False
    await ctx.db.flush()


# --- whole organization, the worker's monthly save, cash flow -------------------------------

async def _org_currency(db: AsyncSession, household_id: uuid.UUID) -> str:
    from app.services.currencies import household_settings

    return (await household_settings(db, household_id)).base_currency


async def _live_projects(db: AsyncSession, household_id: uuid.UUID) -> list[Project]:
    return list((await db.execute(
        select(Project).where(Project.household_id == household_id, Project.deleted_at.is_(None))
        .order_by(Project.name)
    )).scalars().all())


async def org_plan_view(ctx, period: str, *, today: date | None = None):
    """Every project's month converted into the organization's currency, and their total. A project
    whose figures need a missing rate is listed with the rates it needs and left out of the total."""
    from app.schemas.plan import OrgFigures, OrgLimitRead, OrgPlanRead, OrgProjectRead, OrgTotals
    from app.services.budgets import MissingRates, compute_budget_spend

    today = today or date.today()
    db, household_id = ctx.db, ctx.household_id
    currency = await _org_currency(db, household_id)
    book = await load_rate_book(db, household_id)
    first_day = period_bounds(period)[0]
    if period == period_of(today):
        await _carry_limits(db, household_id, None, period)
        await db.flush()
    sums = {k: {"original": ZERO, "projected": ZERO, "actual": ZERO} for k in ("income", "spending")}
    any_original = any_projected = False
    projects: list[OrgProjectRead] = []
    for project in await _live_projects(db, household_id):
        view = await plan_view(ctx, project.id, period, today=today)
        factor = Decimal("1") if project.base_currency == currency else book.lookup(project.base_currency, currency, first_day)
        missing = list(view.missing_rates)
        if factor is None:
            missing.extend(_missing_list({(project.base_currency, currency): first_day}))
        if missing:
            projects.append(OrgProjectRead(project_id=project.id, name=project.name, currency=project.base_currency,
                                           state=view.state, income=None, spending=None, missing_rates=missing))
            continue

        def conv(figures, key):
            value = None if figures is None else getattr(figures, key)
            return None if value is None else value * factor

        out = {}
        for key, figures in (("income", view.totals.income), ("spending", view.totals.spending)):
            converted = OrgFigures(original=conv(figures, "original"), projected=conv(figures, "projected"),
                                   actual=conv(figures, "actual"))
            out[key] = converted
            for part in ("original", "projected", "actual"):
                value = getattr(converted, part)
                if value is not None:
                    sums[key][part] += value
            any_original |= converted.original is not None
            any_projected |= converted.projected is not None
        projects.append(OrgProjectRead(project_id=project.id, name=project.name, currency=project.base_currency,
                                       state=view.state, income=out["income"], spending=out["spending"]))

    def total(key: str) -> OrgFigures:
        s = sums[key]
        return OrgFigures(original=s["original"] if any_original else None,
                          projected=s["projected"] if any_projected else None, actual=s["actual"])

    limits = []
    view = await ctx.balance_view()
    for budget in (await db.execute(
        select(Budget).where(Budget.household_id == household_id, Budget.project_id.is_(None), Budget.period == period)
        .order_by(Budget.created_at)
    )).scalars().all():
        try:
            spent = await compute_budget_spend(db, household_id=household_id, project_id=None, period=period,
                                               view=view, currency=budget.currency)
        except MissingRates:
            spent = None
        limits.append(OrgLimitRead(budget_id=budget.id, name=budget.name, amount=budget.limit_amount,
                                   carry_forward=budget.carry_forward, spent=spent))
    return OrgPlanRead(period=period, currency=currency, projects=projects,
                       totals=OrgTotals(income=total("income"), spending=total("spending")), limits=limits)


async def save_current_months(today: date | None = None) -> int:
    """Save this month's plan for every project of every active organization (idempotent); carry
    organization-wide spending limits. Returns how many months were looked at."""
    import logging

    from app.core import db as core_db
    from app.models.household import Household

    log = logging.getLogger(__name__)
    today = today or date.today()
    period = period_of(today)
    async with core_db.system_session() as system:
        rows = (await system.execute(
            select(Household.id, Household.owner_user_id, Project.id)
            .join(Project, Project.household_id == Household.id)
            .where(Household.is_active.is_(True), Project.deleted_at.is_(None))
        )).all()
    by_household: dict[uuid.UUID, tuple[uuid.UUID, list[uuid.UUID]]] = {}
    for household_id, owner, project_id in rows:
        by_household.setdefault(household_id, (owner, []))[1].append(project_id)
    seen = 0
    for household_id, (owner, project_ids) in by_household.items():
        try:
            async with core_db.SessionFactory() as session:
                async with session.begin():
                    await core_db.set_rls_context(session, household_id=str(household_id), user_id=str(owner))
                    for project_id in project_ids:
                        await ensure_saved(session, household_id=household_id, project_id=project_id, today=today)
                        seen += 1
                    await _carry_limits(session, household_id, None, period)
        except Exception:  # noqa: BLE001 - one organization must not stop the rest
            log.exception("saving the monthly plan failed for household %s", household_id)
    return seen


async def _cash_ids(db: AsyncSession, household_id: uuid.UUID) -> set[uuid.UUID]:
    """Asset accounts flagged cash-or-bank and everything under them (as Reports count cash)."""
    accounts = (await db.execute(
        select(Account.id, Account.parent_account_id, Account.is_cash, Account.type)
        .where(Account.household_id == household_id)
    )).all()
    children: dict[uuid.UUID, list[uuid.UUID]] = {}
    for account_id, parent, _cash, _type in accounts:
        if parent is not None:
            children.setdefault(parent, []).append(account_id)
    out: set[uuid.UUID] = set()
    stack = [a for a, _p, cash, kind in accounts if cash and kind is AccountType.asset]
    while stack:
        current = stack.pop()
        if current not in out:
            out.add(current)
            stack.extend(children.get(current, []))
    return out


async def _planned_totals(db, household_id, project_id: uuid.UUID, period: str, current: str,
                          today: date) -> tuple[Decimal, Decimal]:
    """(planned income, planned spending) of a project's month in its own currency."""
    kinds = await category_kinds(db, household_id)
    if period == current:
        await ensure_saved(db, household_id=household_id, project_id=project_id, today=today)
        figures = {
            line.account_id: line.amount
            for line in (await db.execute(
                select(PlanLine).where(PlanLine.project_id == project_id, PlanLine.period == period)
            )).scalars().all()
        }
    else:
        figures = {a: s.amount for a, s in (await suggest(
            db, household_id=household_id, project_id=project_id, period=period, today=today
        )).items()}
    income = sum((v for a, v in figures.items() if kinds.get(a) == "income"), ZERO)
    spending = sum((v for a, v in figures.items() if kinds.get(a) == "expense"), ZERO)
    return income, spending


async def cash_flow(ctx, project_id: uuid.UUID | None, months_back: int, months_ahead: int,
                    *, today: date | None = None):
    """Month by month: actual cash and bank movement for past months and this month, projected from
    the plan for this month and the months ahead (plus loan principal), in the project's currency,
    or the organization's for the whole organization."""
    from app.models.loan import Loan, LoanInstallment
    from app.schemas.plan import CashFlowMonth, CashFlowRead

    today = today or date.today()
    db, household_id = ctx.db, ctx.household_id
    current = period_of(today)
    if project_id is None:
        projects = await _live_projects(db, household_id)
        currency = await _org_currency(db, household_id)
    else:
        projects = [await _project(db, household_id, project_id)]
        currency = projects[0].base_currency
    scope = [p.id for p in projects]
    book = await load_rate_book(db, household_id)
    converter = Converter(book=book, target=currency, mode="convert")
    cash = await _cash_ids(db, household_id)
    rows = [
        r for r in await ledger_rows(db, household_id=household_id, view=await ctx.balance_view(),
                                     project_ids=scope, date_to=today, account_types=[AccountType.asset])
        if r.account_id in cash
    ] if scope else []
    moves = [(r.date, converter.movement(r)) for r in rows]
    moves = [(d, v) for d, v in moves if v is not None]
    # money in and out is read from the other side of each entry that touches cash, so moving money
    # between two cash accounts (an entry with no other side) is neither
    others = await ledger_rows(db, household_id=household_id, view=await ctx.balance_view(), project_ids=scope,
                               date_to=today, cash_account_ids=cash) if scope and cash else []
    debit_side = {a for a, in (await db.execute(
        select(Account.id).where(Account.household_id == household_id,
                                 Account.type.in_([AccountType.asset, AccountType.expense]))
    )).all()}
    effects = []
    for r in others:
        v = converter.movement(r)
        if v is not None:  # positive = the account's natural side; a debit takes cash, a credit brings it
            effects.append((r.date, -v if r.account_id in debit_side else v))
    missing: dict[tuple[str, str], date] = dict(converter.missing)

    def balance_before(day: date) -> Decimal:
        return sum((v for d, v in moves if d < day), ZERO)

    def flows(start: date, end: date) -> tuple[Decimal, Decimal]:
        inside = [v for d, v in effects if start <= d <= end]
        return sum((v for v in inside if v > 0), ZERO), -sum((v for v in inside if v < 0), ZERO)

    def to_currency(amount: Decimal, from_currency: str, on: date) -> Decimal | None:
        if from_currency == currency or not amount:
            return amount
        rate = book.lookup(from_currency, currency, on)
        if rate is None:
            missing.setdefault((from_currency, currency), on)
            return None
        return amount * rate

    loans = (await db.execute(
        select(Loan.id, Loan.currency).where(Loan.project_id.in_(scope), Loan.active.is_(True))
    )).all() if scope else []
    loan_currency = dict(loans)
    instalments = (await db.execute(
        select(LoanInstallment.loan_id, LoanInstallment.due_date, LoanInstallment.principal)
        .where(LoanInstallment.loan_id.in_(list(loan_currency)), LoanInstallment.status == "scheduled")
    )).all() if loan_currency else []

    months: list[CashFlowMonth] = []
    carried: Decimal | None = None
    for offset in range(-months_back, months_ahead + 1):
        month = shift_period(current, offset)
        start, end = period_bounds(month)
        kind = "past" if offset < 0 else "current" if offset == 0 else "future"
        if kind == "past":
            got_in, got_out = flows(start, end)
            opening = balance_before(start)
            months.append(CashFlowMonth(month=month, kind=kind, starts_with=opening, actual_in=got_in,
                                        actual_out=got_out, projected_in=None, projected_out=None,
                                        loan_principal=None, ends_with_actual=balance_before(end + timedelta(days=1)),
                                        ends_with_projected=None))
            continue
        planned_in = planned_out = ZERO
        for project in projects:
            income, spending = await _planned_totals(db, household_id, project.id, month, current, today)
            income_c = to_currency(income, project.base_currency, start)
            spending_c = to_currency(spending, project.base_currency, start)
            planned_in += income_c or ZERO
            planned_out += spending_c or ZERO
        principal = ZERO
        for loan_id, due, amount in instalments:
            if start <= due <= end:
                principal += to_currency(amount, loan_currency[loan_id], start) or ZERO
        if kind == "current":
            got_in, got_out = flows(start, today)
            opening = balance_before(start)
            now = balance_before(today + timedelta(days=1))
            # what is still to come this month: the planned part not yet seen, and unpaid instalments
            expected = now + max(planned_in - got_in, ZERO) - max(planned_out - got_out, ZERO) - principal
            months.append(CashFlowMonth(month=month, kind=kind, starts_with=opening, actual_in=got_in,
                                        actual_out=got_out, projected_in=planned_in, projected_out=planned_out,
                                        loan_principal=principal, ends_with_actual=now,
                                        ends_with_projected=expected))
            carried = expected
        else:
            opening = carried if carried is not None else balance_before(start)
            ends = opening + planned_in - planned_out - principal
            months.append(CashFlowMonth(month=month, kind=kind, starts_with=opening, actual_in=None,
                                        actual_out=None, projected_in=planned_in, projected_out=planned_out,
                                        loan_principal=principal, ends_with_actual=None,
                                        ends_with_projected=ends))
            carried = ends
    return CashFlowRead(currency=currency, project_id=project_id, months=months,
                        missing_rates=_missing_list(missing))
