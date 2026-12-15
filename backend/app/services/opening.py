"""Opening balances as posted entries against 3100 Opening Balance.

An account's opening balance is the signed amount of its current opening entry: a posted
``is_opening`` transaction with one line on the account's normal side and the opposite line on the
household's opening-balance equity account. Changing it voids the old entry and posts a
replacement (like Correct); the ``account.opening_balance`` column is never written any more.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext
from app.db.seed import OPENING_CODE
from app.models.account import Account
from app.models.enums import AccountType, EntryDirection, NormalBalance, TransactionStatus
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.schemas.transaction import TransactionLineInput
from app.services.account_codes import next_child_code, next_top_level_code
from app.services.headings import assert_posting_accounts
from app.services.hidden_amounts import session_key
from app.services.locks import assert_unlocked, get_lock_date
from app.services.txn_audit import record, summarize
from app.services.txn_lifecycle import (
    assert_account_currencies,
    assert_can_touch_amounts,
    build_lines,
    project_currency,
    stamp_project_rate,
    void_txn,
)

OPENING_NAME = "Opening Balance"
EQUITY_HEADING_CODE = "3000"
OPENING_DESCRIPTION = "Opening balance"
REPLACED_REASON = "opening balance changed"
CHANGED_IN_LEDGER = "opening entries were changed from the ledger; adjust them there"
OPENING_TYPES = frozenset({AccountType.asset, AccountType.liability, AccountType.equity})


async def find_opening_equity_account(
    db: AsyncSession, *, household_id: uuid.UUID
) -> Account | None:
    """Code 3100 (equity), else a system-locked equity account named "Opening Balance"."""
    by_code = (
        await db.execute(
            select(Account).where(
                Account.household_id == household_id,
                Account.code == OPENING_CODE,
                Account.type == AccountType.equity,
            )
        )
    ).scalar_one_or_none()
    if by_code is not None:
        return by_code
    return (
        await db.execute(
            select(Account)
            .where(
                Account.household_id == household_id,
                Account.type == AccountType.equity,
                Account.system_locked.is_(True),
                Account.name == OPENING_NAME,
            )
            .order_by(Account.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()


async def ensure_opening_equity_account(db: AsyncSession, *, household_id: uuid.UUID) -> Account:
    """The household's opening-balance equity account, created (under 3000, else top-level) if
    missing, and always ``system_locked``."""
    account = await find_opening_equity_account(db, household_id=household_id)
    if account is None:
        used = set(
            (await db.execute(select(Account.code).where(Account.household_id == household_id)))
            .scalars()
            .all()
        )
        parent = (
            await db.execute(
                select(Account).where(
                    Account.household_id == household_id,
                    Account.code == EQUITY_HEADING_CODE,
                    Account.type == AccountType.equity,
                )
            )
        ).scalar_one_or_none()
        code = (
            next_child_code(parent.code, used)
            if parent is not None
            else next_top_level_code("3", used)
        )
        account = Account(
            household_id=household_id,
            code=code,
            name=OPENING_NAME,
            type=AccountType.equity,
            normal_balance=NormalBalance.credit,
            parent_account_id=parent.id if parent is not None else None,
            currency=None,
            system_locked=True,
        )
        db.add(account)
        await db.flush()
    elif not account.system_locked:
        account.system_locked = True
        await db.flush()
    return account


async def opening_entries(
    db: AsyncSession, *, household_id: uuid.UUID, account_id: uuid.UUID
) -> list[Transaction]:
    """Every posted, non-deleted opening entry with a line on the account, oldest first.

    Usually one. A Reverse or Correct of an opening entry from the ledger keeps ``is_opening`` on
    the reversal / replacement (Ruling R7), so the opening amount always matches the balance.
    """
    return list(
        (
            await db.execute(
                select(Transaction)
                .where(
                    Transaction.household_id == household_id,
                    Transaction.is_opening.is_(True),
                    Transaction.status == TransactionStatus.posted,
                    Transaction.deleted_at.is_(None),
                    Transaction.id.in_(
                        select(TransactionLine.transaction_id).where(
                            TransactionLine.account_id == account_id
                        )
                    ),
                )
                .options(selectinload(Transaction.lines))
                .order_by(Transaction.created_at, Transaction.id)
            )
        )
        .scalars()
        .all()
    )


def live_opening_entries(entries: list[Transaction]) -> list[Transaction]:
    """``entries`` without the entry/reversal pairs that cancel (an entry plus its posted
    reversal). Reverse + re-set from the form then leaves one live entry the form can edit."""
    by_id = {t.id: t for t in entries}
    dropped: set[uuid.UUID] = set()
    for t in entries:  # oldest first: a reversal of a reversal pairs with what is left
        orig = t.reversal_of_id
        if orig in by_id and orig not in dropped and t.id not in dropped:
            dropped |= {orig, t.id}
    return [t for t in entries if t.id not in dropped]


def signed_on_account(account: Account, txns: list[Transaction]) -> Decimal:
    """Net of the entries' lines on ``account``, positive on its normal side."""
    total = Decimal("0")
    for txn in txns:
        for ln in txn.lines:
            if ln.account_id != account.id:
                continue
            on_normal = (ln.direction is EntryDirection.debit) == (
                account.normal_balance is NormalBalance.debit
            )
            total += ln.amount if on_normal else -ln.amount
    return total


async def _oldest_active_project(db: AsyncSession, *, household_id: uuid.UUID) -> uuid.UUID | None:
    return (
        await db.execute(
            select(Project.id)
            .where(
                Project.household_id == household_id,
                Project.is_archived.is_(False),
                Project.deleted_at.is_(None),
            )
            .order_by(Project.created_at, Project.id)
            .limit(1)
        )
    ).scalar_one_or_none()


async def _valid_project(ctx: RequestContext, project_id: uuid.UUID) -> uuid.UUID:
    found = (
        await ctx.db.execute(
            select(Project.id).where(
                Project.id == project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if found is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    return found


def _opposite(direction: EntryDirection) -> EntryDirection:
    return EntryDirection.credit if direction is EntryDirection.debit else EntryDirection.debit


async def set_opening_balance(
    ctx: RequestContext,
    account: Account,
    amount: Decimal,
    *,
    as_of: date | None,
    project_id: uuid.UUID | None,
) -> None:
    """Make ``amount`` (on the account's normal side; negative flips it) the account's opening
    balance.

    Entry/reversal pairs that cancel are ignored (``live_opening_entries``). Then:

    * Exactly one posted opening entry: void it and post a replacement (unless ``amount`` is 0),
      keeping its date and project unless new ones are given. It must touch only this account and
      the opening-equity account, and carry no amounts hidden from the caller (403).
    * None, or entries netting to zero (fully reversed from the ledger): post a new entry.
    * Anything else (changed from the ledger): 409, to be adjusted there.

    The lock date applies to both the old and the new date.
    """
    db = ctx.db
    if amount != 0 and account.type not in OPENING_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="opening balances apply to asset, liability and equity accounts",
        )
    equity = await ensure_opening_equity_account(db, household_id=ctx.household_id)
    if account.id == equity.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="the opening balance account cannot have an opening balance",
        )
    # Serialise concurrent edits of the same account's opening balance (double submit).
    await db.execute(select(Account.id).where(Account.id == account.id).with_for_update())
    lock_date = await get_lock_date(db, household_id=ctx.household_id)
    entries = live_opening_entries(
        await opening_entries(db, household_id=ctx.household_id, account_id=account.id)
    )
    old: Transaction | None = None
    if len(entries) == 1:
        old = entries[0]
        if any(ln.account_id not in (account.id, equity.id) for ln in old.lines):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CHANGED_IN_LEDGER)
    elif entries and signed_on_account(account, entries) != 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CHANGED_IN_LEDGER)
    if old is None and amount == 0:
        return

    if old is not None:
        if lock_date is not None and old.date <= lock_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"books are locked up to {lock_date.isoformat()}; "
                    "use Reverse on the opening entry instead"
                ),
            )
        ctx.require_project_write(old.project_id)
        assert_can_touch_amounts(ctx, old)

    if amount != 0:
        entry_date = as_of or (old.date if old is not None else date.today())
        assert_unlocked(lock_date, entry_date)
        if project_id is not None:
            target_project = await _valid_project(ctx, project_id)
        elif old is not None:
            target_project = old.project_id
        else:
            target_project = await _oldest_active_project(db, household_id=ctx.household_id)
        if target_project is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="create a project first"
            )
        ctx.require_project_write(target_project)
        await assert_posting_accounts(
            db, household_id=ctx.household_id, account_ids=[account.id, equity.id]
        )

    if old is not None:
        void_txn(ctx, old, REPLACED_REASON)
        await db.flush()
        await record(ctx, action="txn.void", txn=old, details={"reason": REPLACED_REASON})

    if amount == 0:
        return

    normal = (
        EntryDirection.debit
        if account.normal_balance is NormalBalance.debit
        else EntryDirection.credit
    )
    side = normal if amount > 0 else _opposite(normal)
    value = abs(amount)
    # The account's own currency; else keep a replaced entry's (its amount was typed in it); else
    # the project's.
    currency = account.currency or (
        old.currency
        if old is not None and old.project_id == target_project
        else await project_currency(ctx, target_project)
    )
    await assert_account_currencies(ctx, [account.id, equity.id], currency)
    txn = Transaction(
        household_id=ctx.household_id,
        project_id=target_project,
        date=entry_date,
        description=OPENING_DESCRIPTION,
        currency=currency,
        status=TransactionStatus.posted,
        entered_by=ctx.user.id,
        is_opening=True,
        replaces_id=old.id if old is not None else None,
    )
    txn.lines.extend(
        build_lines(
            [
                TransactionLineInput(account_id=account.id, direction=side, amount=value),
                TransactionLineInput(account_id=equity.id, direction=_opposite(side), amount=value),
            ],
            session_key(ctx.db),
        )
    )
    await stamp_project_rate(ctx, txn)
    db.add(txn)
    await db.flush()
    await record(
        ctx,
        action="txn.create",
        txn=txn,
        details={"date": txn.date.isoformat(), "status": txn.status.value, **summarize(txn.lines)},
    )
