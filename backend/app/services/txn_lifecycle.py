"""Transaction lifecycle rules shared by the create / edit / correct / void / reverse endpoints."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext
from app.models.enums import EntryDirection, TransactionStatus
from app.models.payee import Payee
from app.models.transaction import Transaction, TransactionLine
from app.schemas.transaction import TransactionLineInput
from app.services.ledger import (
    BalanceError,
    LineTotals,
    SplitError,
    assert_balanced,
    compute_split,
)
from app.services.locks import assert_unlocked, get_lock_date


def has_hidden_amounts(txn: Transaction) -> bool:
    return any(ln.shadow_amount is not None and ln.shadow_amount > 0 for ln in txn.lines)


def assert_can_touch_amounts(ctx: RequestContext, txn: Transaction) -> None:
    """403 when the entry carries amounts the caller may not see (edit / void / correct / reverse)."""
    if has_hidden_amounts(txn) and not ctx.can_view_shadow(txn.project_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="this entry has amounts you can't see",
        )


def build_lines(payload_lines: list[TransactionLineInput]) -> list[TransactionLine]:
    lines: list[TransactionLine] = []
    try:
        for idx, line_in in enumerate(payload_lines):
            split = compute_split(
                line_in.amount,
                mode=line_in.split_mode,
                percent=line_in.split_percent,
                primary=line_in.split_primary,
            )
            lines.append(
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
    return lines


def assert_balanced_or_422(lines) -> None:
    try:
        assert_balanced(LineTotals(direction=ln.direction, amount=ln.amount) for ln in lines)
    except BalanceError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


async def assert_dates_unlocked(ctx: RequestContext, *dates: date) -> None:
    assert_unlocked(await get_lock_date(ctx.db, household_id=ctx.household_id), *dates)


async def validate_payee(ctx: RequestContext, payee_id: uuid.UUID | None) -> None:
    if payee_id is None:
        return
    found = (
        await ctx.db.execute(
            select(Payee.id).where(Payee.id == payee_id, Payee.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    if found is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid payee")


async def payee_names(ctx: RequestContext, txns: list[Transaction]) -> dict[uuid.UUID, str]:
    ids = {t.payee_id for t in txns if t.payee_id is not None}
    if not ids:
        return {}
    rows = await ctx.db.execute(select(Payee.id, Payee.name).where(Payee.id.in_(ids)))
    return {pid: name for pid, name in rows.all()}


async def replaced_by_ids(ctx: RequestContext, txns: list[Transaction]) -> dict[uuid.UUID, uuid.UUID]:
    ids = [t.id for t in txns]
    if not ids:
        return {}
    rows = await ctx.db.execute(
        select(Transaction.replaces_id, Transaction.id).where(
            Transaction.replaces_id.in_(ids), Transaction.deleted_at.is_(None)
        )
    )
    return {orig: new for orig, new in rows.all()}


async def reversed_by_ids(
    ctx: RequestContext, txns: list[Transaction]
) -> dict[uuid.UUID, uuid.UUID]:
    """Original id -> its posted (live) reversal. A voided reversal no longer counts."""
    ids = [t.id for t in txns]
    if not ids:
        return {}
    rows = await ctx.db.execute(
        select(Transaction.reversal_of_id, Transaction.id).where(
            Transaction.reversal_of_id.in_(ids),
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
        )
    )
    return {orig: rev for orig, rev in rows.all()}


async def assert_not_reversed(ctx: RequestContext, txn: Transaction) -> None:
    """409 when ``txn`` has a posted reversal: voiding or correcting it would double-count."""
    if await reversed_by_ids(ctx, [txn]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this entry was reversed; void the reversal first",
        )


def mirror_lines(txn: Transaction) -> list[TransactionLine]:
    """Copy lines with the direction swapped; the full split is copied server-side."""
    return [
        TransactionLine(
            account_id=ln.account_id,
            direction=(
                EntryDirection.credit if ln.direction is EntryDirection.debit else EntryDirection.debit
            ),
            amount=ln.amount,
            split_mode=ln.split_mode,
            primary_amount=ln.primary_amount,
            shadow_amount=ln.shadow_amount,
            memo=ln.memo,
            sort_order=ln.sort_order,
        )
        for ln in txn.lines
    ]


def void_txn(ctx: RequestContext, txn: Transaction, reason: str) -> None:
    """Mark ``txn`` void (soft: it stays in the ledger history, but no balance counts it)."""
    txn.status = TransactionStatus.void
    txn.voided_at = datetime.now(timezone.utc)
    txn.voided_by = ctx.user.id
    txn.void_reason = reason


def require_status(txn: Transaction, *allowed: TransactionStatus, detail: str) -> None:
    if txn.status not in allowed:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
