"""Transaction lifecycle rules shared by the create / edit / correct / void / reverse endpoints."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext
from app.models.account import Account
from app.models.enums import EntryDirection, TransactionStatus
from app.models.payee import Payee
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.schemas.transaction import TransactionLineInput
from app.services.account_visibility import assert_visible_accounts, hidden_payee_ids
from app.services.hidden_amounts import LineKey, seal
from app.services.ledger import (
    QUANT,
    BalanceError,
    LineTotals,
    SplitError,
    assert_balanced,
    compute_split,
)
from app.services.locks import assert_unlocked, get_lock_date
from app.services.rates import RateBook, load_rate_book


def has_hidden_amounts(txn: Transaction) -> bool:
    return any(ln.hidden_enc is not None for ln in txn.lines)


LOCKED = "locked entries"


def assert_may_hide(ctx: RequestContext, project_id, lines: list[TransactionLine]) -> None:
    """403 when built ``lines`` carry a hidden part the caller may not see in ``project_id``."""
    if any(ln.hidden_enc is not None for ln in lines) and not ctx.can_view_shadow(project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=LOCKED)


UNEVEN_SECONDARY = "the secondary part must be the same on both sides"


def assert_secondary_even(lines: list[TransactionLine]) -> None:
    """422 when the secondary parts of the debit lines differ from those of the credit lines."""
    totals = {"debit": Decimal(0), "credit": Decimal(0)}
    for ln in lines:
        totals[ln.direction] += ln.shadow_amount
    if totals["debit"] != totals["credit"]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=UNEVEN_SECONDARY
        )


def assert_can_touch_amounts(ctx: RequestContext, txn: Transaction) -> None:
    """403 when the entry carries amounts the caller may not see.

    Used by edit, void, correct, reverse, post and the entry's receipt.
    """
    if has_hidden_amounts(txn) and not ctx.can_view_shadow(txn.project_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=LOCKED,
        )


def _sealed_line(key: LineKey, *, hidden, **fields) -> TransactionLine:
    """A new line with its own id and its hidden part sealed under that id (never a copied blob)."""
    line_id = uuid.uuid4()
    line = TransactionLine(id=line_id, hidden_enc=seal(key, line_id, hidden), **fields)
    line.remember_hidden(hidden)
    return line


def build_lines(payload_lines: list[TransactionLineInput], key: LineKey) -> list[TransactionLine]:
    """The one write path for new lines: split, check, and seal the hidden part per line."""
    lines: list[TransactionLine] = []
    try:
        for idx, line_in in enumerate(payload_lines):
            split = compute_split(
                line_in.amount,
                mode=line_in.split_mode,
                percent=line_in.split_percent,
                primary=line_in.split_primary,
            )
            full = line_in.amount.quantize(QUANT, rounding=ROUND_HALF_UP)
            if split.shadow_amount < 0 or split.primary_amount + split.shadow_amount != full:
                raise SplitError("a line's visible and hidden parts don't add up to its amount")
            lines.append(
                _sealed_line(
                    key,
                    hidden=split.shadow_amount,
                    account_id=line_in.account_id,
                    direction=line_in.direction,
                    split_mode=line_in.split_mode,
                    primary_amount=split.primary_amount,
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
    if found is None or found in await hidden_payee_ids(ctx):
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


def mirror_lines(txn: Transaction, key: LineKey) -> list[TransactionLine]:
    """Copy lines with the direction swapped; each hidden part is sealed again for its new line."""
    return [
        _sealed_line(
            key,
            hidden=ln.shadow_amount,
            account_id=ln.account_id,
            direction=(
                EntryDirection.credit if ln.direction is EntryDirection.debit else EntryDirection.debit
            ),
            split_mode=ln.split_mode,
            primary_amount=ln.primary_amount,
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


def no_rate_detail(base: str, quote: str, on: date) -> str:
    return f"no exchange rate for {base} to {quote} on {on.isoformat()}; add it in Exchange rates"


async def project_currency(ctx: RequestContext, project_id: uuid.UUID) -> str:
    return (
        await ctx.db.execute(
            select(Project.base_currency).where(
                Project.id == project_id, Project.household_id == ctx.household_id
            )
        )
    ).scalar_one()


async def stamp_project_rate(
    ctx: RequestContext,
    txn: Transaction,
    *,
    book: RateBook | None = None,
    rate_date: date | None = None,
) -> None:
    """Store the entry's rate to its project currency, as the entry is posted. 422 when the rates
    table has none. Later changes to the table never touch it."""
    target = await project_currency(ctx, txn.project_id)
    if txn.currency == target:
        txn.project_rate = None
        return
    book = book or await load_rate_book(ctx.db, ctx.household_id)
    on = rate_date or txn.date
    rate = book.lookup(txn.currency, target, on)
    if rate is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=no_rate_detail(txn.currency, target, on),
        )
    txn.project_rate = rate


async def assert_account_currencies(ctx: RequestContext, account_ids, currency: str) -> None:
    """422 when a line is on an account that holds a different, fixed currency; 400 on one the
    caller may not know about."""
    await assert_visible_accounts(ctx, account_ids)
    wrong = (
        await ctx.db.execute(
            select(Account)
            .where(
                Account.id.in_(set(account_ids)),
                Account.household_id == ctx.household_id,
                Account.currency.is_not(None),
                Account.currency != currency,
            )
            .order_by(Account.code)
        )
    ).scalars().first()
    if wrong is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"'{wrong.code} {wrong.name}' holds only {wrong.currency}; "
            f"this entry is in {currency}",
        )
