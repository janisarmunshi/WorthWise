"""Flat Budget spend computation — how much has actually been spent against a Budget's
``limit_amount`` for its project + period, so the API/UI can surface a soft "over budget" warning.

Reuses ``compute_account_activity`` (same primitive as ``app.services.envelope``/``balances``) over
every ``expense``-type account, restricted to the budget's ``project_id`` when set (household-wide
otherwise) and to posted, non-deleted transactions within the budget's period month. Pending
(non-posted) transactions never count — the figure only moves once a transaction is posted.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.enums import AccountType
from app.services.balances import BalanceView, compute_account_activity

__all__ = ["compute_budget_spend"]


def _period_bounds(period: str) -> tuple[date, date]:
    year, month = (int(p) for p in period.split("-"))
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end - timedelta(days=1)


async def compute_budget_spend(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    project_id: uuid.UUID | None,
    period: str,
    view: BalanceView | None = None,
) -> Decimal:
    """Net posted expense-account activity for ``period``, scoped to ``project_id`` (household-wide
    when ``None``). Mirrors a Budget's own scoping rules (see app.models.budget.Budget).
    """
    accounts_result = await db.execute(
        select(Account).where(
            Account.household_id == household_id,
            Account.type == AccountType.expense,
        )
    )
    accounts = list(accounts_result.scalars().all())
    if not accounts:
        return Decimal("0")

    date_from, date_to = _period_bounds(period)
    activity = await compute_account_activity(
        db,
        household_id=household_id,
        accounts=accounts,
        date_from=date_from,
        date_to=date_to,
        project_id=project_id,
        view=view,
    )
    return sum(activity.values(), Decimal("0"))
