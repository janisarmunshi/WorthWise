"""Account balance computation.

``current_balance`` is never stored — it is always derived from the net of posted transaction
lines, so it can never drift out of sync with the ledger. Opening balances are posted entries
(``Transaction.is_opening``, see ``app.services.opening``); the ``account.opening_balance`` column
is no longer read. Kept separate from ``app.services.ledger`` (pure, no DB/I/O by design).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import case, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.enums import EntryDirection, NormalBalance, TransactionStatus
from app.models.transaction import Transaction, TransactionLine


@dataclass(frozen=True)
class BalanceView:
    """What a caller may see. ``None`` means unrestricted on that axis.

    ``project_ids``: projects whose lines count (``None`` = all). ``full_amount_project_ids``:
    projects where the full ``amount`` counts; elsewhere only ``primary_amount`` (``None`` = full
    amounts everywhere).
    """

    project_ids: frozenset[uuid.UUID] | None = None
    full_amount_project_ids: frozenset[uuid.UUID] | None = None


def visible_amount(view: BalanceView | None):
    if view is None or view.full_amount_project_ids is None:
        return TransactionLine.amount
    return case(
        (Transaction.project_id.in_(view.full_amount_project_ids), TransactionLine.amount),
        else_=TransactionLine.primary_amount,
    )


def is_restricted(view: BalanceView | None):
    """SQL boolean: the caller sees only primary amounts on this line's project.

    Mirrors ``TransactionLineRead.from_line``: true for every line in such a project, whether or
    not it has a shadow part, so the flag never reveals which entries are split.
    """
    if view is None or view.full_amount_project_ids is None:
        return false()
    return Transaction.project_id.not_in(view.full_amount_project_ids)


def view_conditions(view: BalanceView | None) -> list:
    if view is None or view.project_ids is None:
        return []
    return [Transaction.project_id.in_(view.project_ids)]


def rollup(accounts: list[Account], own: dict[uuid.UUID, Decimal]) -> dict[uuid.UUID, Decimal]:
    """Each account's own balance plus all its descendants' (``accounts`` must hold the tree)."""
    children: dict[uuid.UUID, list[uuid.UUID]] = {}
    for a in accounts:
        if a.parent_account_id is not None:
            children.setdefault(a.parent_account_id, []).append(a.id)
    totals: dict[uuid.UUID, Decimal] = {}

    def total(account_id: uuid.UUID, seen: frozenset[uuid.UUID]) -> Decimal:
        if account_id in totals:
            return totals[account_id]
        value = own.get(account_id, Decimal("0"))
        for child in children.get(account_id, []):
            if child not in seen:  # defensive against cycles
                value += total(child, seen | {account_id})
        totals[account_id] = value
        return value

    return {a.id: total(a.id, frozenset()) for a in accounts}


def _net_for_account(account: Account, sums: dict[EntryDirection, Decimal]) -> Decimal:
    debit = sums.get(EntryDirection.debit, Decimal("0"))
    credit = sums.get(EntryDirection.credit, Decimal("0"))
    return (debit - credit) if account.normal_balance is NormalBalance.debit else (credit - debit)


async def compute_account_balances(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
    view: BalanceView | None = None,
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
            func.sum(visible_amount(view)),
        )
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(
            Transaction.household_id == household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            TransactionLine.account_id.in_(account_ids),
            *view_conditions(view),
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
        balances[account.id] = _net_for_account(account, sums)

    return balances


async def compute_balances_by_currency(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
    view: BalanceView | None = None,
) -> dict[uuid.UUID, dict[str, Decimal]]:
    """``{account_id: {transaction currency: balance}}``, own lines only, normal side positive.

    A currency appears as soon as the account has a line in it, even when it nets to zero.
    """
    accounts = {a.id: a for a in accounts}
    if not accounts:
        return {}
    stmt = (
        select(
            TransactionLine.account_id,
            Transaction.currency,
            TransactionLine.direction,
            func.sum(visible_amount(view)),
        )
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(
            Transaction.household_id == household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            TransactionLine.account_id.in_(list(accounts)),
            *view_conditions(view),
        )
        .group_by(TransactionLine.account_id, Transaction.currency, TransactionLine.direction)
    )
    sums: dict[tuple[uuid.UUID, str], dict[EntryDirection, Decimal]] = {}
    for account_id, currency, direction, total in (await db.execute(stmt)).all():
        sums.setdefault((account_id, currency), {})[direction] = total or Decimal("0")
    out: dict[uuid.UUID, dict[str, Decimal]] = {}
    for (account_id, currency), by_direction in sums.items():
        out.setdefault(account_id, {})[currency] = _net_for_account(
            accounts[account_id], by_direction
        )
    return out


async def compute_account_activity(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
    date_from: date | None = None,
    date_to: date | None = None,
    project_id: uuid.UUID | None = None,
    view: BalanceView | None = None,
) -> dict[uuid.UUID, Decimal]:
    """Return ``{account_id: net_activity}`` for posted transactions within ``[date_from, date_to]``
    (either bound may be omitted for an open range). It's the period's movement only, used by
    envelope budgeting (activity within one month) and period-bucketed reports.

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
        *view_conditions(view),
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
            func.sum(visible_amount(view)),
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
    view: BalanceView | None = None,
) -> dict[uuid.UUID, Decimal]:
    """Balance per account at the end of ``as_of`` — the net of all activity up to that date
    (opening entries included). Used by the net-worth report to build a trend series (call once
    per sampled date).
    """
    accounts = list(accounts)
    activity = await compute_account_activity(db, household_id=household_id, accounts=accounts, date_to=as_of, view=view
    )
    return {a.id: activity.get(a.id, Decimal("0")) for a in accounts}


async def compute_opening_amounts(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    accounts: Iterable[Account],
    equity_account_id: uuid.UUID | None,
    view: BalanceView | None = None,
) -> dict[uuid.UUID, Decimal]:
    """``{account_id: signed opening amount}`` from current (posted, non-deleted) opening entries.

    Positive means the account's normal side. The equity account's own offset lines are not an
    opening balance of it, so they are skipped. One grouped query for any number of accounts.
    """
    accounts = [a for a in accounts if a.id != equity_account_id]
    if not accounts:
        return {}
    stmt = (
        select(
            TransactionLine.account_id,
            TransactionLine.direction,
            func.sum(visible_amount(view)),
        )
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(
            Transaction.household_id == household_id,
            Transaction.is_opening.is_(True),
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            TransactionLine.account_id.in_([a.id for a in accounts]),
            *view_conditions(view),
        )
        .group_by(TransactionLine.account_id, TransactionLine.direction)
    )
    sums: dict[uuid.UUID, dict[EntryDirection, Decimal]] = {}
    for account_id, direction, total in (await db.execute(stmt)).all():
        sums.setdefault(account_id, {})[direction] = total or Decimal("0")
    return {a.id: _net_for_account(a, sums.get(a.id, {})) for a in accounts}
