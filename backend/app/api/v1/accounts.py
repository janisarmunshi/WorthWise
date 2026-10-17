"""Shared chart of accounts (household-scoped)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.account import Account
from app.schemas.account import AccountCreate, AccountRead, AccountUpdate
from app.services.balances import compute_account_balances

router = APIRouter(tags=["accounts"])


async def _get_owned_account(ctx: RequestContext, account_id: uuid.UUID) -> Account:
    result = await ctx.db.execute(
        select(Account).where(
            Account.id == account_id,
            Account.household_id == ctx.household_id,
        )
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="account not found")
    return account


async def _assert_valid_parent(
    ctx: RequestContext,
    *,
    parent_account_id: uuid.UUID | None,
    self_id: uuid.UUID | None,
) -> None:
    """Reject a parent from another household, or one that would create a cycle."""
    if parent_account_id is None:
        return

    result = await ctx.db.execute(
        select(Account).where(Account.id == parent_account_id)
    )
    parent = result.scalar_one_or_none()
    if parent is None or parent.household_id != ctx.household_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid parent_account_id")

    # Walk up from the proposed parent; if we hit self_id, it's a cycle.
    if self_id is not None:
        cursor: Account | None = parent
        seen: set[uuid.UUID] = set()
        while cursor is not None:
            if cursor.id == self_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="parent_account_id would create a cycle",
                )
            if cursor.id in seen:
                break  # defensive: shouldn't happen with valid data
            seen.add(cursor.id)
            if cursor.parent_account_id is None:
                break
            result = await ctx.db.execute(
                select(Account).where(Account.id == cursor.parent_account_id)
            )
            cursor = result.scalar_one_or_none()


@router.get("/accounts", response_model=list[AccountRead])
async def list_accounts(
    active_only: bool = True,
    ctx: RequestContext = Depends(require_household),
) -> list[AccountRead]:
    stmt = select(Account).where(Account.household_id == ctx.household_id)
    if active_only:
        stmt = stmt.where(Account.is_active.is_(True))
    stmt = stmt.order_by(Account.code)
    result = await ctx.db.execute(stmt)
    accounts = list(result.scalars().all())

    balances = await compute_account_balances(ctx.db, household_id=ctx.household_id, accounts=accounts)
    out = []
    for a in accounts:
        read = AccountRead.model_validate(a)
        read.current_balance = balances.get(a.id, Decimal("0"))
        out.append(read)
    return out


@router.post("/accounts", response_model=AccountRead, status_code=status.HTTP_201_CREATED)
async def create_account(
    payload: AccountCreate,
    ctx: RequestContext = Depends(require_permission("project.manage")),
) -> AccountRead:
    # Enforce unique code within the household before insert for a friendly error.
    existing = await ctx.db.execute(
        select(Account.id).where(
            Account.household_id == ctx.household_id,
            Account.code == payload.code,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"account code '{payload.code}' already exists",
        )

    await _assert_valid_parent(ctx, parent_account_id=payload.parent_account_id, self_id=None)

    account = Account(
        household_id=ctx.household_id,
        code=payload.code,
        name=payload.name,
        type=payload.type,
        subtype=payload.subtype,
        parent_account_id=payload.parent_account_id,
        normal_balance=payload.normal_balance,
        currency=payload.currency.upper() if payload.currency else None,
        opening_balance=payload.opening_balance,
    )
    ctx.db.add(account)
    await ctx.db.flush()
    # A brand-new account has no transactions yet: current_balance == opening_balance.
    read = AccountRead.model_validate(account)
    read.current_balance = account.opening_balance
    return read


@router.patch("/accounts/{account_id}", response_model=AccountRead)
async def update_account(
    account_id: uuid.UUID,
    payload: AccountUpdate,
    ctx: RequestContext = Depends(require_permission("project.manage")),
) -> AccountRead:
    account = await _get_owned_account(ctx, account_id)
    data = payload.model_dump(exclude_unset=True)

    if "parent_account_id" in data and account.system_locked:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="system accounts cannot be reparented",
        )
    if "parent_account_id" in data:
        await _assert_valid_parent(ctx, parent_account_id=data["parent_account_id"], self_id=account.id)
    if data.get("currency"):
        data["currency"] = data["currency"].upper()

    for field, value in data.items():
        setattr(account, field, value)
    await ctx.db.flush()

    balances = await compute_account_balances(ctx.db, household_id=ctx.household_id, accounts=[account])
    read = AccountRead.model_validate(account)
    read.current_balance = balances.get(account.id, Decimal("0"))
    return read
