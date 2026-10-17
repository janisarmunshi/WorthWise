"""Account balance computation.

``current_balance`` is never stored — it is always derived from
``opening_balance + net(posted transaction lines)`` so it can never drift out of sync with the
ledger. Kept separate from ``app.services.ledger`` (pure, no DB/I/O by design).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.enums import EntryDirection, NormalBalance, TransactionStatus
from app.models.transaction import Transaction, TransactionLine


def _net_for_account(account: Account, sums: dict[EntryDirection, Decimal]) -> Decimal:
    debit = sums.get(EntryDirection.debit, Decimal("0"))
    credit = sums.get(EntryDirection.credit, Decimal("0"))
    return (debit - credit) if account.normal_balance is NormalBalance.debit else (credit - debit)


async def compute_account_balances(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
) -> dict[uuid.UUID, Decimal]:
    """Return ``{account_id: current_balance}`` for the given accounts.

    Only ``posted`` and non-deleted transactions count. One grouped query regardless of how many
    accounts are passed in.
    """
    accounts = list(accounts)
    account_ids = [a.id for a in accounts]
    if not account_ids:
        return {}

    stmt = (
        select(
            TransactionLine.account_id,
            TransactionLine.direction,
            func.sum(TransactionLine.amount),
        )
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(
            Transaction.household_id == household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            TransactionLine.account_id.in_(account_ids),
        )
        .group_by(TransactionLine.account_id, TransactionLine.direction)
    )
    result = await db.execute(stmt)

    net_by_account: dict[uuid.UUID, dict[EntryDirection, Decimal]] = {}
    for account_id, direction, total in result.all():
        net_by_account.setdefault(account_id, {})[direction] = total or Decimal("0")

    balances: dict[uuid.UUID, Decimal] = {}
    for account in accounts:
        sums = net_by_account.get(account.id, {})
        balances[account.id] = account.opening_balance + _net_for_account(account, sums)

    return balances


async def compute_account_activity(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
    date_from: date | None = None,
    date_to: date | None = None,
    project_id: uuid.UUID | None = None,
) -> dict[uuid.UUID, Decimal]:
    """Return ``{account_id: net_activity}`` for posted transactions within ``[date_from, date_to]``
    (either bound may be omitted for an open range). Unlike ``compute_account_balances``, this does
    NOT add ``opening_balance`` — it's the period's movement only, used by envelope budgeting
    (activity within one month) and period-bucketed reports.

    ``project_id``, when given, restricts to that project's transactions only (used by flat
    Budget spend tracking — see ``app.services.budgets``); omitted, activity is household-wide.
    """
    accounts = list(accounts)
    account_ids = [a.id for a in accounts]
    if not account_ids:
        return {}

    conditions = [
        Transaction.household_id == household_id,
        Transaction.status == TransactionStatus.posted,
        Transaction.deleted_at.is_(None),
        TransactionLine.account_id.in_(account_ids),
    ]
    if date_from is not None:
        conditions.append(Transaction.date >= date_from)
    if date_to is not None:
        conditions.append(Transaction.date <= date_to)
    if project_id is not None:
        conditions.append(Transaction.project_id == project_id)

    stmt = (
        select(
            TransactionLine.account_id,
            TransactionLine.direction,
            func.sum(TransactionLine.amount),
        )
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(*conditions)
        .group_by(TransactionLine.account_id, TransactionLine.direction)
    )
    result = await db.execute(stmt)

    net_by_account: dict[uuid.UUID, dict[EntryDirection, Decimal]] = {}
    for account_id, direction, total in result.all():
        net_by_account.setdefault(account_id, {})[direction] = total or Decimal("0")

    return {account.id: _net_for_account(account, net_by_account.get(account.id, {})) for account in accounts}


async def compute_balances_as_of(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
    as_of: date,
) -> dict[uuid.UUID, Decimal]:
    """Balance per account at the end of ``as_of`` — ``opening_balance + net(activity up to that
    date)``. Used by the net-worth report to build a trend series (call once per sampled date).
    """
    accounts = list(accounts)
    activity = await compute_account_activity(db, household_id=household_id, accounts=accounts, date_to=as_of)
    return {a.id: a.opening_balance + activity.get(a.id, Decimal("0")) for a in accounts}
