"""Which accounts someone who cannot open every project may know about.

The chart belongs to the whole household, but a bank or card used only in projects a person cannot
open would tell them where the money is kept. Such an account is left out for them until it is used
in a project they can open. Income, spending and equity accounts, headings over a listed account,
and accounts nobody has used yet stay in the list, so entry forms keep working.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from sqlalchemy import select

from app.models.account import Account
from app.models.enums import AccountType
from app.models.holding import Holding
from app.models.loan import Loan
from app.models.recurring_entry import RecurringEntry
from app.models.transaction import Transaction, TransactionLine

if TYPE_CHECKING:
    from app.api.deps import RequestContext

HOLDS_MONEY = frozenset({AccountType.asset, AccountType.liability})


async def _uses(ctx: RequestContext) -> set[tuple[uuid.UUID, uuid.UUID]]:
    """(account, project) pairs: entries, and what recurring entries, loans and deposits will use."""
    db, household = ctx.db, ctx.household_id
    pairs = {
        (account, project)
        for account, project in (
            await db.execute(
                select(TransactionLine.account_id, Transaction.project_id)
                .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                .where(Transaction.household_id == household, Transaction.deleted_at.is_(None))
                .distinct()
            )
        ).all()
    }
    for project, *accounts in (
        await db.execute(
            select(Loan.project_id, Loan.loan_account_id, Loan.pay_account_id).where(
                Loan.household_id == household
            )
        )
    ).all() + (
        await db.execute(
            select(Holding.project_id, Holding.account_id, Holding.pay_account_id).where(
                Holding.household_id == household
            )
        )
    ).all():
        pairs |= {(account, project) for account in accounts if account is not None}
    for project, lines in (
        await db.execute(
            select(RecurringEntry.project_id, RecurringEntry.lines).where(
                RecurringEntry.household_id == household
            )
        )
    ).all():
        pairs |= {(uuid.UUID(str(ln["account_id"])), project) for ln in lines}
    return pairs


async def hidden_account_ids(ctx: RequestContext) -> set[uuid.UUID]:
    """Accounts to leave out for this caller; empty for anyone who can open every project."""
    open_projects = ctx.accessible_project_ids()
    if open_projects is None:
        return set()
    pairs = await _uses(ctx)
    here = {account for account, project in pairs if project in open_projects}
    elsewhere = {account for account, _ in pairs} - here
    if not elsewhere:
        return set()
    rows = (
        await ctx.db.execute(
            select(Account.id, Account.parent_account_id, Account.type).where(
                Account.household_id == ctx.household_id
            )
        )
    ).all()
    hidden = {i for i, _, type_ in rows if i in elsewhere and type_ in HOLDS_MONEY}
    parent_of = {i: parent for i, parent, _ in rows}
    for i in parent_of.keys() - hidden:
        # the headings over a listed account are listed, or it would drop out of the tree
        above, seen = parent_of[i], set()
        while above is not None and above not in seen:
            hidden.discard(above)
            seen.add(above)
            above = parent_of.get(above)
    return hidden


async def assert_visible_accounts(ctx: RequestContext, account_ids: Iterable[uuid.UUID]) -> None:
    """400, without naming the account: using it in an open project would reveal it."""
    if set(account_ids) & await hidden_account_ids(ctx):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="one of these accounts is used only in projects you cannot open; "
            "choose another, or ask the owner to use it in this project first",
        )
