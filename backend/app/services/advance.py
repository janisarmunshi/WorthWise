"""Entries received or paid in advance for a later month.

The person enters the money as it happened (bank and income, or spending and bank) and picks the
month it belongs to. When the entry is posted, its income and spending lines move onto the locked
accounts "Received in advance" / "Paid in advance", and the app posts a clearing entry on the 1st
of that month moving the same amounts (hidden parts included) back to the income and spending
accounts. The clearing entry points at its advance through ``advance_of_id`` and is changed only
through it.
"""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext
from app.models.account import Account
from app.models.enums import AccountType, EntryDirection, TransactionStatus
from app.models.transaction import Transaction
from app.services.headings import ADVANCE_PAID, ADVANCE_RECEIVED
from app.services.hidden_amounts import session_key
from app.services.system_accounts import ensure_advance_paid, ensure_advance_received
from app.services.txn_audit import record, summarize
from app.services.txn_lifecycle import _sealed_line

MONTH_DETAIL = "Choose one of the 12 months after this entry's month"
ELIGIBLE_DETAIL = "Only an entry with an income or spending line can be an advance"
CLEARING_LOCKED = "This entry comes from an advance; change the entry it came from."
_PL = (AccountType.income, AccountType.expense)


def validate_advance_month(entry_date: date, month: date) -> date:
    """The 1st of ``month``, which must be one of the 12 months after the entry's own month."""
    first = month.replace(day=1)
    ahead = (first.year - entry_date.year) * 12 + first.month - entry_date.month
    if not 1 <= ahead <= 12:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=MONTH_DETAIL)
    return first


async def _types(ctx: RequestContext, account_ids) -> dict[uuid.UUID, AccountType]:
    rows = await ctx.db.execute(
        select(Account.id, Account.type).where(
            Account.household_id == ctx.household_id, Account.id.in_(set(account_ids))
        )
    )
    return dict(rows.all())


async def assert_eligible(ctx: RequestContext, account_ids, *, is_opening: bool = False) -> None:
    """422 unless the entry has an income or spending line (and is not an opening entry)."""
    types = await _types(ctx, account_ids)
    if is_opening or not any(t in _PL for t in types.values()):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=ELIGIBLE_DETAIL)


def _opposite(direction: EntryDirection) -> EntryDirection:
    return EntryDirection.credit if direction is EntryDirection.debit else EntryDirection.debit


async def make_pair(ctx: RequestContext, txn: Transaction, month: date) -> Transaction:
    """Move ``txn``'s income and spending lines onto the advance accounts and post the clearing
    entry on ``month`` (its 1st). ``txn`` is posted and flushed; returns the clearing entry."""
    types = await _types(ctx, [ln.account_id for ln in txn.lines])
    moved = sorted((ln for ln in txn.lines if types.get(ln.account_id) in _PL), key=lambda ln: ln.sort_order)
    received = paid = None
    if any(types[ln.account_id] is AccountType.income for ln in moved):
        received = await ensure_advance_received(ctx.db, ctx.household_id)
    if any(types[ln.account_id] is AccountType.expense for ln in moved):
        paid = await ensure_advance_paid(ctx.db, ctx.household_id)
    label = f"Advance for {month:%B %Y}"
    clearing = Transaction(
        household_id=txn.household_id,
        project_id=txn.project_id,
        date=month,
        description=f"{label}: {txn.description}" if txn.description else label,
        counterparty=txn.counterparty,
        payee_id=txn.payee_id,
        reference_no=txn.reference_no,
        currency=txn.currency,
        # the advance account must net to exactly zero in the project currency
        project_rate=txn.project_rate,
        status=TransactionStatus.posted,
        entered_by=ctx.user.id,
        advance_of_id=txn.id,
    )
    key = session_key(ctx.db)
    for i, ln in enumerate(moved):
        advance = received if types[ln.account_id] is AccountType.income else paid
        assert advance is not None
        common = {"split_mode": ln.split_mode, "primary_amount": ln.primary_amount, "memo": ln.memo}
        clearing.lines.append(
            _sealed_line(key, hidden=ln.shadow_amount, account_id=advance.id,
                         direction=_opposite(ln.direction), sort_order=2 * i, **common)
        )
        clearing.lines.append(
            _sealed_line(key, hidden=ln.shadow_amount, account_id=ln.account_id,
                         direction=ln.direction, sort_order=2 * i + 1, **common)
        )
        ln.account_id = advance.id
    txn.advance_month = month
    ctx.db.add(clearing)
    await ctx.db.flush()
    await record(ctx, action="txn.advance", txn=clearing,
                 details={"advance_of": str(txn.id), "month": month.isoformat(), **summarize(clearing.lines)})
    return clearing


def assert_not_clearing(txn: Transaction) -> None:
    """409 for a clearing entry: it changes only with the advance it came from."""
    if txn.advance_of_id is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CLEARING_LOCKED)


async def clearing_of(ctx: RequestContext, txn: Transaction) -> Transaction | None:
    """The live (not void) clearing entry of an advance, locked for this request."""
    if txn.advance_month is None:
        return None
    return (
        await ctx.db.execute(
            select(Transaction)
            .options(selectinload(Transaction.lines))
            .where(
                Transaction.advance_of_id == txn.id,
                Transaction.household_id == ctx.household_id,
                Transaction.status != TransactionStatus.void,
                Transaction.deleted_at.is_(None),
            )
            .with_for_update()
        )
    ).scalars().first()


async def links(
    ctx: RequestContext, txns: list[Transaction]
) -> dict[uuid.UUID, tuple[uuid.UUID, list[uuid.UUID | None]]]:
    """For each advance among ``txns`` with a live clearing entry: that entry's id and, parallel to
    the advance's lines, the income or spending account each advance line stands for."""
    ids = [t.id for t in txns if t.advance_month is not None]
    if not ids:
        return {}
    clearings = (
        await ctx.db.execute(
            select(Transaction).options(selectinload(Transaction.lines)).where(
                Transaction.advance_of_id.in_(ids),
                Transaction.status != TransactionStatus.void,
                Transaction.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    advance_ids = set(
        (
            await ctx.db.execute(
                select(Account.id).where(
                    Account.household_id == ctx.household_id,
                    Account.system_key.in_((ADVANCE_RECEIVED, ADVANCE_PAID)),
                )
            )
        ).scalars().all()
    )
    by_orig = {c.advance_of_id: c for c in clearings}
    out: dict[uuid.UUID, tuple[uuid.UUID, list[uuid.UUID | None]]] = {}
    for t in txns:
        c = by_orig.get(t.id)
        if c is None:
            continue
        sources = iter(
            ln.account_id for ln in sorted(c.lines, key=lambda ln: ln.sort_order) if ln.account_id not in advance_ids
        )
        out[t.id] = (c.id, [next(sources, None) if ln.account_id in advance_ids else None for ln in t.lines])
    return out


async def origin_dates(ctx: RequestContext, txns: list[Transaction]) -> dict[uuid.UUID, date]:
    """For each clearing entry among ``txns``: the date of the advance it came from."""
    wanted = {t.advance_of_id for t in txns if t.advance_of_id is not None}
    if not wanted:
        return {}
    rows = await ctx.db.execute(
        select(Transaction.id, Transaction.date).where(
            Transaction.id.in_(wanted), Transaction.household_id == ctx.household_id
        )
    )
    dates = dict(rows.all())
    return {t.id: dates[t.advance_of_id] for t in txns if t.advance_of_id in dates}
