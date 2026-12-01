"""The one grouped query reports are built from."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.account import Account
from app.models.enums import AccountType, EntryDirection, TransactionStatus
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.services.balances import BalanceView, view_conditions, visible_amount
from app.services.reporting.values import LedgerRow


def payee_key(payee_id: uuid.UUID | None, counterparty: str | None) -> str:
    if payee_id is not None:
        return f"p:{payee_id}"
    if counterparty and counterparty.strip():
        return f"c:{counterparty.strip()}"
    return "none"


def posted_conditions(household_id: uuid.UUID, view: BalanceView | None) -> list:
    return [
        Transaction.household_id == household_id,
        Transaction.status == TransactionStatus.posted,
        Transaction.deleted_at.is_(None),
        *view_conditions(view),
    ]


def has_line_on(account_ids: Collection[uuid.UUID]):
    """SQL: the transaction has a line on one of ``account_ids``."""
    other = aliased(TransactionLine)
    return Transaction.id.in_(
        select(other.transaction_id).where(other.account_id.in_(account_ids))
    )


async def ledger_rows(
    db: AsyncSession,
    *,
    household_id: uuid.UUID,
    view: BalanceView | None,
    project_ids: Collection[uuid.UUID],
    date_from: date | None = None,
    date_to: date | None = None,
    account_types: Collection[AccountType] | None = None,
    cash_account_ids: Collection[uuid.UUID] | None = None,
    by_payee: bool = False,
) -> list[LedgerRow]:
    """Posted lines in the caller's visible amounts, one row per account, project, currency, date,
    stored rate and direction. Amounts are positive on the natural side of the account's type
    (debit for assets and expenses, credit for the rest), so a contra account reduces its total.

    ``cash_account_ids`` restricts to the *other* lines of transactions that touch cash.
    """
    amount = visible_amount(view)
    on_natural = (TransactionLine.direction == EntryDirection.debit) == (
        Account.type.in_([AccountType.asset, AccountType.expense])
    )
    group = [
        TransactionLine.account_id,
        Transaction.project_id,
        Transaction.currency,
        Project.base_currency,
        Transaction.date,
        Transaction.project_rate,
        TransactionLine.direction,
        Account.type,
    ]
    if by_payee:
        group += [Transaction.payee_id, Transaction.counterparty]
    signed = func.sum(case((on_natural, amount), else_=-amount))

    conditions = posted_conditions(household_id, view)
    conditions.append(Transaction.project_id.in_(project_ids))
    if date_from is not None:
        conditions.append(Transaction.date >= date_from)
    if date_to is not None:
        conditions.append(Transaction.date <= date_to)
    if account_types is not None:
        conditions.append(Account.type.in_(account_types))
    if cash_account_ids is not None:
        conditions.append(has_line_on(cash_account_ids))
        conditions.append(TransactionLine.account_id.not_in(cash_account_ids))

    stmt = (
        select(*group, signed)
        .select_from(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .join(Project, Project.id == Transaction.project_id)
        .join(Account, Account.id == TransactionLine.account_id)
        .where(*conditions)
        .group_by(*group)
    )
    rows = []
    for r in (await db.execute(stmt)).all():
        account_id, project_id, currency, project_currency, day, rate = r[:6]
        rows.append(
            LedgerRow(
                account_id=account_id,
                project_id=project_id,
                currency=currency,
                project_currency=project_currency,
                date=day,
                project_rate=rate,
                amount=r[-1],
                payee_key=payee_key(r[8], r[9]) if by_payee else None,
            )
        )
    return rows
