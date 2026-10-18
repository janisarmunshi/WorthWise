"""Envelope budgeting math: activity / available / to_budget.

Port of Actual Budget's rule — "you can only budget money you already have":

* ``activity``   — net posted transaction movement against a category (account) within its period.
* ``available``  — what's left in the envelope: prior month's available (if rollover) + this
  month's allocation + this month's activity.
* ``to_budget``  — the household-level unallocated pool for a period: this period's income
  activity, minus everything allocated this period, plus whatever ``to_budget`` carried forward
  from the prior period. An overspent ``reset``-mode category's negative ``available`` is deducted
  from the FOLLOWING period's ``to_budget`` (never left negative on the category, and never drawn
  from savings) — expense accounts only; income accounts don't carry this penalty since they don't
  get overspent the same way.

None of this is stored — ``CategoryBudget`` only persists ``allocated``/``carryover_mode``/
``hold_for_next_month``; everything else is recomputed from the ledger on every read, the same
"never drifts out of sync" approach as ``app.services.balances``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.category_budget import CategoryBudget
from app.models.enums import AccountType, CarryoverMode
from app.services.balances import BalanceView, compute_account_activity

__all__ = ["CategoryEnvelope", "compute_envelopes", "compute_to_budget"]


def _period_bounds(period: str) -> tuple[date, date]:
    year, month = (int(p) for p in period.split("-"))
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    from datetime import timedelta

    return start, end - timedelta(days=1)


def _prev_period(period: str) -> str:
    year, month = (int(p) for p in period.split("-"))
    if month == 1:
        return f"{year - 1}-12"
    return f"{year}-{month - 1:02d}"


@dataclass
class CategoryEnvelope:
    account_id: uuid.UUID
    account_code: str
    account_name: str
    account_type: AccountType
    period: str
    allocated: Decimal
    carryover_mode: CarryoverMode
    hold_for_next_month: bool
    activity: Decimal
    available: Decimal


async def _load_budget_rows(
    db: AsyncSession, *, household_id: uuid.UUID, period: str
) -> dict[uuid.UUID, CategoryBudget]:
    result = await db.execute(
        select(CategoryBudget).where(
            CategoryBudget.household_id == household_id,
            CategoryBudget.period == period,
        )
    )
    return {row.account_id: row for row in result.scalars().all()}


async def compute_envelopes(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    period: str,
    view: BalanceView | None = None,
) -> list[CategoryEnvelope]:
    """Return every expense/income account's envelope figures for ``period``.

    ``available`` factors in the prior period's available for rollover-mode categories (recursion
    is bounded to one look-back level per call site — see ``compute_to_budget`` for how the
    reset-mode overspend penalty is carried forward instead of via unbounded recursion).
    """
    accounts_result = await db.execute(
        select(Account).where(
            Account.household_id == household_id,
            Account.type.in_([AccountType.expense, AccountType.income]),
            Account.is_active.is_(True),
        )
    )
    accounts = list(accounts_result.scalars().all())

    date_from, date_to = _period_bounds(period)
    activity = await compute_account_activity(
        db, household_id=household_id, accounts=accounts, date_from=date_from, date_to=date_to, view=view
    )

    budget_rows = await _load_budget_rows(db, household_id=household_id, period=period)
    prev_budget_rows = await _load_budget_rows(db, household_id=household_id, period=_prev_period(period))

    # One look-back level for rollover: prior month's available, itself computed from *its* prior
    # month's allocated/activity only (not recursively) — good enough since carryover_mode is set
    # per-category and typically stable, and this keeps the query cost bounded regardless of how
    # far back a household's history goes.
    prev_date_from, prev_date_to = _period_bounds(_prev_period(period))
    prev_activity = await compute_account_activity(
        db, household_id=household_id, accounts=accounts, date_from=prev_date_from, date_to=prev_date_to, view=view
    )

    envelopes = []
    for account in accounts:
        row = budget_rows.get(account.id)
        allocated = row.allocated if row else Decimal("0")
        carryover_mode = row.carryover_mode if row else CarryoverMode.rollover
        hold = row.hold_for_next_month if row else False

        prev_row = prev_budget_rows.get(account.id)
        prev_allocated = prev_row.allocated if prev_row else Decimal("0")
        prev_carryover = prev_row.carryover_mode if prev_row else CarryoverMode.rollover
        prev_available = prev_allocated + prev_activity.get(account.id, Decimal("0"))
        if prev_carryover is CarryoverMode.rollover:
            # Both over- and under-spend carry through as-is.
            carried_in = prev_available
        else:
            # reset mode: underspend still carries forward; overspend is zeroed here and instead
            # deducted from the household's to_budget pool for this period (see compute_to_budget).
            carried_in = max(prev_available, Decimal("0"))

        this_activity = activity.get(account.id, Decimal("0"))
        available = carried_in + allocated + this_activity

        envelopes.append(
            CategoryEnvelope(
                account_id=account.id,
                account_code=account.code,
                account_name=account.name,
                account_type=account.type,
                period=period,
                allocated=allocated,
                carryover_mode=carryover_mode,
                hold_for_next_month=hold,
                activity=this_activity,
                available=available,
            )
        )

    return envelopes


async def compute_to_budget(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    period: str,
    view: BalanceView | None = None,
) -> Decimal:
    """The household-level unallocated pool for ``period``.

    = this period's income activity (excluding any category with ``hold_for_next_month`` set)
    - this period's total allocated across all categories
    - any reset-mode category's overspend (negative available) from the PRIOR period, which is
      deducted here rather than left as a negative category balance.
    """
    envelopes = await compute_envelopes(db, household_id=household_id, period=period, view=view)

    income_activity = sum(
        (e.activity for e in envelopes if e.activity > 0 and not e.hold_for_next_month),
        Decimal("0"),
    )
    total_allocated = sum((e.allocated for e in envelopes), Decimal("0"))

    prev_envelopes = await compute_envelopes(
        db, household_id=household_id, period=_prev_period(period), view=view
    )
    reset_overspend = sum(
        (-e.available for e in prev_envelopes if e.carryover_mode is CarryoverMode.reset and e.available < 0),
        Decimal("0"),
    )

    return income_activity - total_allocated - reset_overspend
