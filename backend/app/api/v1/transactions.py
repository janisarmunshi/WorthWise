"""Transactions: create (double-entry + primary/shadow split), list, read, post/void.

Reads are redacted per the caller's shadow visibility for the relevant project.
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext, require_household, require_permission
from app.models.account import Account
from app.models.enums import TransactionStatus
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.schemas.transaction import (
    TransactionCreate,
    TransactionLineInput,
    TransactionRead,
)
from app.services.headings import assert_posting_accounts
from app.services.ledger import (
    BalanceError,
    LineTotals,
    SplitError,
    assert_balanced,
    compute_split,
)
from app.services.locks import assert_unlocked, get_lock_date

router = APIRouter(tags=["transactions"])


async def _load_transaction(ctx: RequestContext, txn_id: uuid.UUID) -> Transaction:
    """The txn, or 404 if it is absent or in a project the caller has no access to."""
    result = await ctx.db.execute(
        select(Transaction)
        .where(
            Transaction.id == txn_id,
            Transaction.household_id == ctx.household_id,
            Transaction.deleted_at.is_(None),
        )
        .options(selectinload(Transaction.lines))
    )
    txn = result.scalar_one_or_none()
    if txn is None or not ctx.can_access_project(txn.project_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="transaction not found")
    return txn


async def _validate_accounts(ctx: RequestContext, lines: list[TransactionLineInput]) -> None:
    account_ids = {ln.account_id for ln in lines}
    result = await ctx.db.execute(
        select(Account.id).where(
            Account.id.in_(account_ids),
            Account.household_id == ctx.household_id,
        )
    )
    found = set(result.scalars().all())
    missing = account_ids - found
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unknown account ids: {sorted(str(m) for m in missing)}",
        )


@router.post("/transactions", response_model=TransactionRead, status_code=status.HTTP_201_CREATED)
async def create_transaction(
    payload: TransactionCreate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> TransactionRead:
    # Project must belong to the active household.
    project = (
        await ctx.db.execute(
            select(Project).where(
                Project.id == payload.project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    ctx.require_project_write(project.id)

    await _validate_accounts(ctx, payload.lines)
    # Drafts are checked too: the lock and heading rules hold from the moment of creation.
    assert_unlocked(await get_lock_date(ctx.db, household_id=ctx.household_id), payload.date)
    await assert_posting_accounts(
        ctx.db, household_id=ctx.household_id, account_ids=[ln.account_id for ln in payload.lines]
    )

    txn = Transaction(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        date=payload.date,
        description=payload.description,
        counterparty=payload.counterparty,
        reference_no=payload.reference_no,
        currency=payload.currency.upper(),
        status=payload.status,
        entered_by=ctx.user.id,
    )

    try:
        for idx, line_in in enumerate(payload.lines):
            split = compute_split(
                line_in.amount,
                mode=line_in.split_mode,
                percent=line_in.split_percent,
                primary=line_in.split_primary,
            )
            txn.lines.append(
                TransactionLine(
                    account_id=line_in.account_id,
                    direction=line_in.direction,
                    amount=line_in.amount,
                    split_mode=line_in.split_mode,
                    primary_amount=split.primary_amount,
                    shadow_amount=split.shadow_amount,
                    memo=line_in.memo,
                    sort_order=idx,
                )
            )
    except SplitError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    # Double-entry: a posted transaction must balance. Drafts may be unbalanced while editing.
    if payload.status is TransactionStatus.posted:
        _assert_balanced_or_422(payload.lines)

    ctx.db.add(txn)
    await ctx.db.flush()

    can_view = ctx.can_view_shadow(txn.project_id)
    return TransactionRead.from_transaction(txn, can_view_shadow=can_view)


@router.get("/transactions", response_model=list[TransactionRead])
async def list_transactions(
    project_id: uuid.UUID | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=50, le=200),
    ctx: RequestContext = Depends(require_household),
) -> list[TransactionRead]:
    stmt = (
        select(Transaction)
        .where(
            Transaction.household_id == ctx.household_id,
            Transaction.deleted_at.is_(None),
        )
        .options(selectinload(Transaction.lines))
        .order_by(Transaction.date.desc(), Transaction.created_at.desc())
        .limit(limit)
    )
    if project_id is not None:
        stmt = stmt.where(Transaction.project_id == project_id)
    accessible = ctx.accessible_project_ids()
    if accessible is not None:
        stmt = stmt.where(Transaction.project_id.in_(accessible))
    if date_from is not None:
        stmt = stmt.where(Transaction.date >= date_from)
    if date_to is not None:
        stmt = stmt.where(Transaction.date <= date_to)

    result = await ctx.db.execute(stmt)
    return [
        TransactionRead.from_transaction(
            txn, can_view_shadow=ctx.can_view_shadow(txn.project_id)
        )
        for txn in result.scalars().all()
    ]


@router.get("/transactions/{txn_id}", response_model=TransactionRead)
async def read_transaction(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(require_household),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    return TransactionRead.from_transaction(
        txn, can_view_shadow=ctx.can_view_shadow(txn.project_id)
    )


@router.post("/transactions/{txn_id}/post", response_model=TransactionRead)
async def post_transaction(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    ctx.require_project_write(txn.project_id)
    if txn.status is TransactionStatus.void:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="cannot post a void txn")
    _assert_balanced_or_422(txn.lines)
    assert_unlocked(await get_lock_date(ctx.db, household_id=ctx.household_id), txn.date)
    await assert_posting_accounts(
        ctx.db, household_id=ctx.household_id, account_ids=[ln.account_id for ln in txn.lines]
    )
    txn.status = TransactionStatus.posted
    await ctx.db.flush()
    return TransactionRead.from_transaction(
        txn, can_view_shadow=ctx.can_view_shadow(txn.project_id)
    )


@router.post("/transactions/{txn_id}/void", response_model=TransactionRead)
async def void_transaction(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    ctx.require_project_write(txn.project_id)
    txn.status = TransactionStatus.void
    await ctx.db.flush()
    return TransactionRead.from_transaction(
        txn, can_view_shadow=ctx.can_view_shadow(txn.project_id)
    )


def _assert_balanced_or_422(lines) -> None:
    try:
        assert_balanced(LineTotals(direction=ln.direction, amount=ln.amount) for ln in lines)
    except BalanceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
