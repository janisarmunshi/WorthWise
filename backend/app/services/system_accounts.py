"""Accounts the app itself posts to for transfers between currencies.

They are made the first time they are needed and found again by ``Account.system_key``, so a new
name never makes a second one.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.seed import COA_ADDONS
from app.models.account import Account
from app.models.enums import AccountType, NormalBalance
from app.services.account_codes import next_child_code, next_top_level_code
from app.services.headings import ADVANCE_PAID, ADVANCE_RECEIVED, CURRENCY_EXCHANGE, EXCHANGE_GAIN_LOSS, heading_ids

CURRENCY_EXCHANGE_NAME = "Currency exchange"
EXCHANGE_GAIN_LOSS_NAME = "Exchange loss and gain"
ADVANCE_RECEIVED_NAME = "Received in advance"
ADVANCE_PAID_NAME = "Paid in advance"

# left free, so a template added later still finds its own codes unused
_TEMPLATE_CODES = frozenset(row[0] for rows in COA_ADDONS.values() for row in rows)
_MAX_CODE_ATTEMPTS = 3


async def _by_key(db: AsyncSession, household_id: uuid.UUID, key: str) -> Account | None:
    return (
        await db.execute(
            select(Account).where(Account.household_id == household_id, Account.system_key == key)
        )
    ).scalar_one_or_none()


async def _locked_lookup(db: AsyncSession, household_id: uuid.UUID, key: str) -> Account | None:
    """The account, or None while holding a lock (until commit) that lets one request make it."""
    found = await _by_key(db, household_id, key)
    if found is not None:
        return found
    lock = func.hashtextextended(f"system-account:{household_id}", 0)
    await db.execute(select(func.pg_advisory_xact_lock(lock)))
    return await _by_key(db, household_id, key)


async def _create(
    db: AsyncSession,
    household_id: uuid.UUID,
    *,
    key: str,
    name: str,
    type_: AccountType,
    normal: NormalBalance,
    heading: str,
    locked: bool,
) -> Account:
    for _ in range(_MAX_CODE_ATTEMPTS):
        accounts = (
            (await db.execute(select(Account).where(Account.household_id == household_id)))
            .scalars()
            .all()
        )
        used = {a.code for a in accounts} | _TEMPLATE_CODES
        parent = next((a for a in accounts if a.code == heading and a.type is type_), None)
        code = (
            next_child_code(heading, used)
            if parent is not None
            else next_top_level_code(heading[0], used)
        )
        account = Account(
            household_id=household_id,
            code=code,
            name=name,
            type=type_,
            normal_balance=normal,
            parent_account_id=parent.id if parent is not None else None,
            currency=None,
            system_locked=locked,
            system_key=key,
        )
        try:
            # Savepoint: someone adding an account at this moment may take the code first.
            async with db.begin_nested():
                db.add(account)
                await db.flush()
            return account
        except IntegrityError:
            continue
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="could not allocate an account code, please retry",
    )


async def ensure_currency_exchange(db: AsyncSession, household_id: uuid.UUID) -> Account:
    """The locked equity account both halves of a transfer are balanced against."""
    found = await _locked_lookup(db, household_id, CURRENCY_EXCHANGE)
    return found or await _create(
        db,
        household_id,
        key=CURRENCY_EXCHANGE,
        name=CURRENCY_EXCHANGE_NAME,
        type_=AccountType.equity,
        normal=NormalBalance.credit,
        heading="3000",
        locked=True,
    )


async def ensure_exchange_gain_loss(db: AsyncSession, household_id: uuid.UUID) -> Account:
    """The expense account transfer fees go to: the household's own if it has one by that name."""
    found = await _locked_lookup(db, household_id, EXCHANGE_GAIN_LOSS)
    if found is not None:
        if not found.is_active:  # in use again, so it must be back in the account list
            found.is_active = True
            await db.flush()
        return found
    named = (
        (
            await db.execute(
                select(Account)
                .where(
                    Account.household_id == household_id,
                    func.lower(Account.name) == EXCHANGE_GAIN_LOSS_NAME.lower(),
                    Account.type == AccountType.expense,
                    Account.is_active.is_(True),
                    Account.currency.is_(None),
                )
                .order_by(Account.code)
            )
        )
        .scalars()
        .all()
    )
    headings = await heading_ids(db, household_id=household_id)
    mine = next((a for a in named if a.id not in headings), None)
    if mine is not None:
        mine.system_key = EXCHANGE_GAIN_LOSS
        await db.flush()
        return mine
    return await _create(
        db,
        household_id,
        key=EXCHANGE_GAIN_LOSS,
        name=EXCHANGE_GAIN_LOSS_NAME,
        type_=AccountType.expense,
        normal=NormalBalance.debit,
        heading="5000",
        locked=False,
    )


async def ensure_advance_received(db: AsyncSession, household_id: uuid.UUID) -> Account:
    """The locked liability where money received for a later month waits for that month."""
    found = await _locked_lookup(db, household_id, ADVANCE_RECEIVED)
    return found or await _create(
        db,
        household_id,
        key=ADVANCE_RECEIVED,
        name=ADVANCE_RECEIVED_NAME,
        type_=AccountType.liability,
        normal=NormalBalance.credit,
        heading="2000",
        locked=True,
    )


async def ensure_advance_paid(db: AsyncSession, household_id: uuid.UUID) -> Account:
    """The locked asset where money paid for a later month waits for that month."""
    found = await _locked_lookup(db, household_id, ADVANCE_PAID)
    return found or await _create(
        db,
        household_id,
        key=ADVANCE_PAID,
        name=ADVANCE_PAID_NAME,
        type_=AccountType.asset,
        normal=NormalBalance.debit,
        heading="1000",
        locked=True,
    )
