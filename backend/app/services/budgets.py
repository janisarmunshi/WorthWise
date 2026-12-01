"""Flat Budget spend computation — how much has actually been spent against a Budget's
``limit_amount`` for its project + period, so the API/UI can surface a soft "over budget" warning.

Uses the reporting engine (``app.services.reporting``) over every ``expense``-type account, restricted to the budget's ``project_id`` when set (household-wide
otherwise) and to posted, non-deleted transactions within the budget's period month. Pending
(non-posted) transactions never count — the figure only moves once a transaction is posted.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import AccountType
from app.models.project import Project
from app.services.balances import BalanceView
from app.services.currencies import household_settings
from app.services.rates import load_rate_book
from app.services.reporting.query import ledger_rows
from app.services.reporting.values import Converter

__all__ = ["MissingRates", "compute_budget_spend"]


def _period_bounds(period: str) -> tuple[date, date]:
    year, month = (int(p) for p in period.split("-"))
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end - timedelta(days=1)


class MissingRates(Exception):
    """Spending can't be totalled: the rates table lacks ``missing`` ((from, to) -> date)."""

    def __init__(self, missing: dict[tuple[str, str], date]):
        super().__init__(missing)
        self.missing = missing


async def compute_budget_spend(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    project_id: uuid.UUID | None,
    period: str,
    view: BalanceView | None = None,
    currency: str | None = None,
) -> Decimal:
    """Net posted expense-account activity for ``period``, in ``currency`` (default: the
    project's, or the organisation's when ``project_id`` is ``None``). Scoped to ``project_id``
    (household-wide when ``None``). Raises ``MissingRates``.
    """
    stmt = select(Project.id, Project.base_currency).where(Project.household_id == household_id)
    if project_id is not None:
        stmt = stmt.where(Project.id == project_id)
    projects = dict((await db.execute(stmt)).all())
    if currency is None:
        currency = (
            projects.get(project_id)
            if project_id is not None
            else (await household_settings(db, household_id)).base_currency
        )
    if currency is None or not projects:
        return Decimal("0")

    date_from, date_to = _period_bounds(period)
    rows = await ledger_rows(
        db,
        household_id=household_id,
        view=view,
        project_ids=list(projects),
        date_from=date_from,
        date_to=date_to,
        account_types=[AccountType.expense],
    )
    converter = Converter(
        book=await load_rate_book(db, household_id), target=currency, mode="convert"
    )
    total = Decimal("0")
    for row in rows:
        total += converter.movement(row) or Decimal("0")
    if converter.missing:
        raise MissingRates(converter.missing)
    return total
