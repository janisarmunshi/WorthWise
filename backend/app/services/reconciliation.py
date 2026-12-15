"""Reconciliation sums and the lock on reconciled entries.

An amount is "signed" to the account's own side: a debit raises a debit-normal account (bank, cash)
and a credit raises a credit-normal one (card, loan), so a statement balance can be compared
without thinking about debits and credits.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, select

from app.api.deps import RequestContext
from app.models.account import Account
from app.models.enums import EntryDirection, NormalBalance, TransactionStatus
from app.models.reconciliation import Reconciliation
from app.models.transaction import Transaction, TransactionLine
from app.services.hidden_amounts import hidden_sums


def _own_side(account: Account) -> EntryDirection:
    if account.normal_balance is NormalBalance.debit:
        return EntryDirection.debit
    return EntryDirection.credit


def signed(account: Account, direction: EntryDirection, amount: Decimal) -> Decimal:
    own = _own_side(account)
    return amount if direction is own else -amount


def _signed_sql(account: Account):
    """The primary amount signed to the account's side; hidden parts are added separately."""
    own = _own_side(account)
    primary = TransactionLine.primary_amount
    return case((TransactionLine.direction == own, primary), else_=-primary)


def live_lines(ctx: RequestContext, account_id: uuid.UUID, currency: str):
    """Lines of posted, live entries on the account in one currency."""
    return (
        Transaction.household_id == ctx.household_id,
        Transaction.deleted_at.is_(None),
        Transaction.status == TransactionStatus.posted,
        Transaction.currency == currency,
        TransactionLine.account_id == account_id,
    )


async def cleared_balance(ctx: RequestContext, account: Account, rec: Reconciliation) -> Decimal:
    """Everything already reconciled on the account plus what this pass has ticked."""
    done = select(Reconciliation.id).where(
        Reconciliation.household_id == ctx.household_id,
        Reconciliation.account_id == account.id,
        Reconciliation.completed_at.is_not(None),
    )
    cleared = (
        *live_lines(ctx, account.id, rec.currency),
        TransactionLine.reconciliation_id.in_(done)
        | (TransactionLine.reconciliation_id == rec.id),
    )
    total = Decimal(
        (
            await ctx.db.execute(
                select(func.coalesce(func.sum(_signed_sql(account)), 0))
                .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                .where(*cleared)
            )
        ).scalar_one()
    )
    # reconciling is open only to callers who see full amounts everywhere (see the API's gate)
    keyed = (
        select(TransactionLine.direction)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(*cleared)
    )
    for (direction,), hidden in (await hidden_sums(ctx.db, keyed, view=None)).items():
        total += signed(account, direction, hidden)
    return total


async def assert_not_reconciled(ctx: RequestContext, txn: Transaction) -> None:
    """409 when any line of the entry was reconciled; reversing it is the way to correct it."""
    found = (
        await ctx.db.execute(
            select(Reconciliation.statement_date)
            .join(TransactionLine, TransactionLine.reconciliation_id == Reconciliation.id)
            .where(
                TransactionLine.transaction_id == txn.id,
                Reconciliation.completed_at.is_not(None),
            )
            .limit(1)
        )
    ).first()
    if found is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"this entry was reconciled with the statement of {found[0].isoformat()} "
            "and is locked; "
            "reverse it to correct it, or reopen that reconciliation",
        )
