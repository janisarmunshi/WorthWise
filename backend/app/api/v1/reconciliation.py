"""Bank reconciliation: tick entries off against a statement until the difference is zero."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select, update

from app.api.deps import RequestContext, require_permission
from app.models.account import Account
from app.models.enums import AccountType
from app.models.reconciliation import Reconciliation
from app.models.transaction import Transaction, TransactionLine
from app.schemas.reconciliation import (
    ClearLines,
    ReconciliationRead,
    ReconciliationStart,
    ReconciliationState,
    ReconciliationUpdate,
    ReconLine,
)
from app.services.currencies import assert_known_currency
from app.services.reconciliation import cleared_balance, live_lines, signed

router = APIRouter(tags=["reconciliation"])


def _gate(ctx: RequestContext) -> None:
    """Amounts are summed in full, so only a caller who sees full amounts everywhere may reconcile."""
    if not ctx.sees_full_amounts(None):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="reconciling needs access to the full amounts on every project",
        )


async def _account(ctx: RequestContext, account_id: uuid.UUID) -> Account:
    account = (
        await ctx.db.execute(
            select(Account).where(Account.id == account_id, Account.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="account not found")
    if account.type not in (AccountType.asset, AccountType.liability):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="only bank, cash, card and other asset or liability accounts are reconciled",
        )
    return account


async def _rec(ctx: RequestContext, rec_id: uuid.UUID) -> tuple[Reconciliation, Account]:
    rec = (
        await ctx.db.execute(
            select(Reconciliation).where(Reconciliation.id == rec_id, Reconciliation.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="reconciliation not found")
    return rec, await _account(ctx, rec.account_id)


async def _read(ctx: RequestContext, rec: Reconciliation, account: Account) -> ReconciliationRead:
    cleared = await cleared_balance(ctx, account, rec)
    diff = rec.statement_balance - cleared
    return ReconciliationRead(
        id=rec.id, account_id=rec.account_id, currency=rec.currency, statement_date=rec.statement_date,
        statement_balance=rec.statement_balance, completed_at=rec.completed_at,
        cleared_balance=cleared, difference=diff, balanced=diff == 0,
    )


def _require_open(rec: Reconciliation) -> None:
    if rec.completed_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this reconciliation is already completed")


@router.get("/accounts/{account_id}/reconciliation", response_model=ReconciliationState)
async def reconciliation_state(
    account_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ReconciliationState:
    _gate(ctx)
    account = await _account(ctx, account_id)
    recs = (
        await ctx.db.execute(
            select(Reconciliation)
            .where(Reconciliation.household_id == ctx.household_id, Reconciliation.account_id == account.id)
            .order_by(Reconciliation.statement_date.desc(), Reconciliation.created_at.desc())
        )
    ).scalars().all()
    open_rec = next((r for r in recs if r.completed_at is None), None)
    completed = [r for r in recs if r.completed_at is not None]
    lines: list[ReconLine] = []
    if open_rec is not None:
        rows = (
            await ctx.db.execute(
                select(TransactionLine, Transaction)
                .join(Transaction, Transaction.id == TransactionLine.transaction_id)
                .where(
                    *live_lines(ctx, account.id, open_rec.currency),
                    Transaction.date <= open_rec.statement_date,
                    (TransactionLine.reconciliation_id.is_(None)) | (TransactionLine.reconciliation_id == open_rec.id),
                )
                .order_by(Transaction.date, Transaction.created_at, TransactionLine.sort_order)
            )
        ).all()
        lines = [
            ReconLine(
                line_id=ln.id, transaction_id=t.id, date=t.date, description=t.description or t.counterparty,
                reference_no=t.reference_no, amount=signed(account, ln.direction, ln.amount),
                cleared=ln.reconciliation_id == open_rec.id,
            )
            for ln, t in rows
        ]
    return ReconciliationState(
        account_id=account.id,
        currency=open_rec.currency if open_rec else account.currency,
        open=await _read(ctx, open_rec, account) if open_rec else None,
        last_completed=await _read(ctx, completed[0], account) if completed else None,
        lines=lines,
        history=[await _read(ctx, r, account) for r in completed[:12]],
    )


@router.post("/accounts/{account_id}/reconciliations", response_model=ReconciliationRead, status_code=status.HTTP_201_CREATED)
async def start_reconciliation(
    account_id: uuid.UUID,
    payload: ReconciliationStart,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ReconciliationRead:
    _gate(ctx)
    account = await _account(ctx, account_id)
    still_open = (
        await ctx.db.execute(
            select(Reconciliation.id).where(
                Reconciliation.account_id == account.id, Reconciliation.completed_at.is_(None)
            )
        )
    ).first()
    if still_open is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="finish or cancel the open reconciliation first")
    code = payload.currency or account.currency
    if code is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="this account holds several currencies: choose the currency of the statement",
        )
    code = await assert_known_currency(ctx.db, code)
    if account.currency and account.currency != code:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"this account holds only {account.currency}"
        )
    rec = Reconciliation(
        household_id=ctx.household_id, account_id=account.id, currency=code,
        statement_date=payload.statement_date, statement_balance=payload.statement_balance,
        created_by=ctx.user.id,
    )
    ctx.db.add(rec)
    await ctx.db.flush()
    return await _read(ctx, rec, account)


@router.patch("/reconciliations/{rec_id}", response_model=ReconciliationRead)
async def update_reconciliation(
    rec_id: uuid.UUID,
    payload: ReconciliationUpdate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ReconciliationRead:
    _gate(ctx)
    rec, account = await _rec(ctx, rec_id)
    _require_open(rec)
    if payload.statement_date is not None and payload.statement_date != rec.statement_date:
        # entries ticked that fall after a new, earlier date are let go
        if payload.statement_date < rec.statement_date:
            later = select(Transaction.id).where(Transaction.date > payload.statement_date)
            await ctx.db.execute(
                update(TransactionLine)
                .where(TransactionLine.reconciliation_id == rec.id, TransactionLine.transaction_id.in_(later))
                .values(reconciliation_id=None)
            )
        rec.statement_date = payload.statement_date
    if payload.statement_balance is not None:
        rec.statement_balance = payload.statement_balance
    await ctx.db.flush()
    return await _read(ctx, rec, account)


@router.post("/reconciliations/{rec_id}/clear", response_model=ReconciliationRead)
async def clear_lines(
    rec_id: uuid.UUID,
    payload: ClearLines,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ReconciliationRead:
    """Tick (or untick) lines of the account in this reconciliation."""
    _gate(ctx)
    rec, account = await _rec(ctx, rec_id)
    _require_open(rec)
    eligible = (
        await ctx.db.execute(
            select(TransactionLine.id)
            .join(Transaction, Transaction.id == TransactionLine.transaction_id)
            .where(
                TransactionLine.id.in_(payload.line_ids),
                *live_lines(ctx, account.id, rec.currency),
                Transaction.date <= rec.statement_date,
                (TransactionLine.reconciliation_id.is_(None)) | (TransactionLine.reconciliation_id == rec.id),
            )
        )
    ).scalars().all()
    if len(set(eligible)) != len(set(payload.line_ids)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="some of these entries cannot be ticked: they are dated after the statement, "
            "in another currency, already reconciled, or no longer posted",
        )
    await ctx.db.execute(
        update(TransactionLine)
        .where(TransactionLine.id.in_(eligible))
        .values(reconciliation_id=rec.id if payload.cleared else None)
    )
    await ctx.db.flush()
    return await _read(ctx, rec, account)


@router.post("/reconciliations/{rec_id}/complete", response_model=ReconciliationRead)
async def complete_reconciliation(
    rec_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ReconciliationRead:
    _gate(ctx)
    rec, account = await _rec(ctx, rec_id)
    _require_open(rec)
    read = await _read(ctx, rec, account)
    if not read.balanced:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"the ticked entries are {abs(read.difference)} {'short of' if read.difference > 0 else 'over'} "
            "the statement balance; tick the missing entries or correct the balance",
        )
    rec.completed_at = datetime.now(UTC)
    await ctx.db.flush()
    return await _read(ctx, rec, account)


@router.post("/reconciliations/{rec_id}/reopen", response_model=ReconciliationRead)
async def reopen_reconciliation(
    rec_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ReconciliationRead:
    """Reopen the latest completed pass of an account, unlocking its entries."""
    _gate(ctx)
    rec, account = await _rec(ctx, rec_id)
    if rec.completed_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this reconciliation is already open")
    newer = (
        await ctx.db.execute(
            select(Reconciliation.id).where(
                Reconciliation.account_id == account.id,
                Reconciliation.id != rec.id,
                (Reconciliation.completed_at.is_(None)) | (Reconciliation.statement_date > rec.statement_date)
                | ((Reconciliation.statement_date == rec.statement_date) & (Reconciliation.created_at > rec.created_at)),
            )
        )
    ).first()
    if newer is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="only the latest reconciliation can be reopened, and not while another is open",
        )
    rec.completed_at = None
    await ctx.db.flush()
    return await _read(ctx, rec, account)


@router.delete("/reconciliations/{rec_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_reconciliation(
    rec_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> Response:
    """Throw away an open reconciliation; the entries it ticked go back to unticked."""
    _gate(ctx)
    rec, _account_ = await _rec(ctx, rec_id)
    _require_open(rec)
    await ctx.db.execute(update(TransactionLine).where(TransactionLine.reconciliation_id == rec.id).values(reconciliation_id=None))
    await ctx.db.delete(rec)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
