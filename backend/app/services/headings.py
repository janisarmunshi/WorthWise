"""Accounts nobody posts to by hand: headings (with at least one child) and Currency exchange."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account


# the equity account behind transfers between currencies (app.services.system_accounts)
CURRENCY_EXCHANGE = "currency_exchange"


async def heading_ids(db: AsyncSession, *, household_id: uuid.UUID) -> set[uuid.UUID]:
    """Accounts with at least one child, active or not."""
    result = await db.execute(
        select(Account.parent_account_id)
        .where(Account.household_id == household_id, Account.parent_account_id.is_not(None))
        .distinct()
    )
    return set(result.scalars().all())


def heading_detail(account: Account) -> str:
    return f"'{account.code} {account.name}' is a heading account; post to one of its sub-accounts"


async def assert_posting_accounts(
    db: AsyncSession, *, household_id: uuid.UUID, account_ids: Iterable[uuid.UUID]
) -> None:
    ids = set(account_ids)
    exchange = (
        await db.execute(
            select(Account).where(
                Account.id.in_(ids),
                Account.household_id == household_id,
                Account.system_key == CURRENCY_EXCHANGE,
            )
        )
    ).scalars().first()
    if exchange is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"'{exchange.code} {exchange.name}' is used only by transfers between currencies",
        )
    bad = ids & await heading_ids(db, household_id=household_id)
    if not bad:
        return
    account = (
        await db.execute(
            select(Account)
            .where(Account.id.in_(bad), Account.household_id == household_id)
            .order_by(Account.code)
        )
    ).scalars().first()
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=heading_detail(account))
