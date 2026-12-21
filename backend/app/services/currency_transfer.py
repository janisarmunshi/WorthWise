"""Transfers between currencies: two ordinary entries, each balanced in its own currency.

Both halves share ``Transaction.transfer_id`` and are balanced against the Currency exchange account.
They are made, voided, reversed and replaced together or not at all, and only by someone who may
change entries in both projects. Someone who can open one project sees that half only: nothing here
may put the other half's project, account, currency, amounts or id into an entry, its history or an
error that person can get.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext
from app.models.account import Account
from app.models.enums import (
    AccountType,
    EntryDirection,
    ProjectAccessLevel,
    TransactionStatus,
)
from app.models.project import Project
from app.models.transaction import Transaction
from app.schemas.transaction import CurrencyTransferCreate, TransactionLineInput, TransferSide
from app.services import attachments as att
from app.services.currencies import assert_known_currency
from app.services.headings import assert_posting_accounts
from app.services.hidden_amounts import session_key
from app.services.system_accounts import ensure_currency_exchange, ensure_exchange_gain_loss
from app.services.txn_audit import record, summarize
from app.services.txn_lifecycle import (
    assert_account_currencies,
    assert_balanced_or_422,
    assert_dates_unlocked,
    build_lines,
    stamp_project_rate,
    validate_payee,
)

SENT = "Currency transfer sent"
ARRIVED = "Currency transfer received"
OTHER_VOIDED = "currency transfer cancelled"
TRANSFER_LOCKED = (
    "this entry is part of a transfer between currencies; "
    "changing it needs the right to change both of its projects"
)
HOLDS_MONEY = frozenset({AccountType.asset, AccountType.liability})

DR, CR = EntryDirection.debit, EntryDirection.credit


async def _lock_other_half(ctx: RequestContext, txn: Transaction) -> Transaction | None:
    """The other half, with both held until commit and ``txn`` itself read again.

    Two people changing the transfer from opposite sides take turns (always locking in id order, so
    they cannot block each other), and the second sees what the first did.
    """
    pair = (
        Transaction.household_id == ctx.household_id,
        Transaction.transfer_id == txn.transfer_id,
        Transaction.deleted_at.is_(None),
    )
    await ctx.db.execute(select(Transaction.id).where(*pair).order_by(Transaction.id).with_for_update())
    halves = (
        await ctx.db.execute(
            select(Transaction)
            .where(*pair)
            .options(selectinload(Transaction.lines))
            .execution_options(populate_existing=True)
        )
    ).scalars().all()
    return next((t for t in halves if t.id != txn.id), None)


async def other_half_to_change(ctx: RequestContext, txn: Transaction) -> Transaction | None:
    """None for an ordinary entry; the other half of a transfer; 403 when the caller may not change
    it. Never None for a half on its own: that would change one side and leave the other."""
    if txn.transfer_id is None:
        return None
    other = await _lock_other_half(ctx, txn)
    if other is not None:
        try:
            await ctx.require_entry_rights(other.project_id, [ln.account_id for ln in other.lines])
            return other
        except HTTPException:
            pass  # one message for every reason, so it says nothing about the other project
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=TRANSFER_LOCKED)


async def visible_others(
    ctx: RequestContext, txns: list[Transaction]
) -> dict[uuid.UUID, tuple[uuid.UUID, bool]]:
    """Entry id -> the other half's id and whether the caller may change the pair, only where the
    caller can open the other half's project."""
    shared = {t.transfer_id for t in txns if t.transfer_id is not None}
    if not shared:
        return {}
    rows = (
        await ctx.db.execute(
            select(Transaction.transfer_id, Transaction.id, Transaction.project_id).where(
                Transaction.household_id == ctx.household_id,
                Transaction.transfer_id.in_(shared),
                Transaction.deleted_at.is_(None),
            )
        )
    ).all()
    halves: dict[uuid.UUID, dict[uuid.UUID, uuid.UUID]] = {}
    for transfer, txn_id, project in rows:
        if ctx.can_access_project(project):
            halves.setdefault(transfer, {})[txn_id] = project

    def may_change(*projects: uuid.UUID) -> bool:
        return ctx.has_permission("transaction.create") and all(
            ctx.can_access_project(p, ProjectAccessLevel.editor) for p in projects
        )

    return {
        t.id: (other, may_change(t.project_id, project))
        for t in txns
        if t.transfer_id is not None
        for other, project in halves.get(t.transfer_id, {}).items()
        if other != t.id
    }


async def _check_side(ctx: RequestContext, side: TransferSide) -> str:
    """The side's currency, after checking its project, account and the caller's rights."""
    project = (
        await ctx.db.execute(
            select(Project.id).where(
                Project.id == side.project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    await ctx.require_entry_rights(side.project_id, [side.account_id])
    account = (
        await ctx.db.execute(
            select(Account).where(
                Account.id == side.account_id, Account.household_id == ctx.household_id
            )
        )
    ).scalar_one_or_none()
    if account is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="unknown account")
    if account.type not in HOLDS_MONEY:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="money moves between accounts you own or owe: choose bank, cash, card, "
            "investment or loan accounts",
        )
    await assert_posting_accounts(
        ctx.db, household_id=ctx.household_id, account_ids=[side.account_id]
    )
    currency = await assert_known_currency(ctx.db, side.currency)
    await assert_account_currencies(ctx, [side.account_id], currency)
    return currency


def _line(
    account_id: uuid.UUID, direction: EntryDirection, amount: Decimal
) -> TransactionLineInput:
    return TransactionLineInput(account_id=account_id, direction=direction, amount=amount)


async def _half(
    ctx: RequestContext,
    side: TransferSide,
    currency: str,
    on: date,
    lines: list[TransactionLineInput],
    **fields,
) -> Transaction:
    assert_balanced_or_422(lines)
    txn = Transaction(
        household_id=ctx.household_id,
        project_id=side.project_id,
        date=on,
        currency=currency,
        status=TransactionStatus.posted,
        entered_by=ctx.user.id,
        **fields,
    )
    txn.lines.extend(build_lines(lines, session_key(ctx.db)))
    await stamp_project_rate(ctx, txn)
    return txn


async def _build(
    ctx: RequestContext, body: CurrencyTransferCreate
) -> tuple[Transaction, Transaction]:
    """Both halves, checked and added to the session (not yet audited): ``(sent, arrived)``."""
    sent_in = await _check_side(ctx, body.sent)
    arrived_in = await _check_side(ctx, body.arrived)
    if body.sent.account_id == body.arrived.account_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="the two accounts must differ"
        )
    if sent_in == arrived_in:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="both sides are in the same currency; use an ordinary transfer",
        )
    await validate_payee(ctx, body.payee_id)
    await assert_dates_unlocked(ctx, body.date)

    exchange = await ensure_currency_exchange(ctx.db, ctx.household_id)
    out = [_line(exchange.id, DR, body.sent.amount)]
    if body.fee > 0:
        fee = await ensure_exchange_gain_loss(ctx.db, ctx.household_id)
        await assert_posting_accounts(ctx.db, household_id=ctx.household_id, account_ids=[fee.id])
        await assert_account_currencies(ctx, [fee.id], sent_in)
        out.append(_line(fee.id, DR, body.fee))
    out.append(_line(body.sent.account_id, CR, body.sent.amount + body.fee))
    into = [
        _line(body.arrived.account_id, DR, body.arrived.amount),
        _line(exchange.id, CR, body.arrived.amount),
    ]

    typed = (body.description or "").strip() or None
    link = uuid.uuid4()
    sent = await _half(
        ctx, body.sent, sent_in, body.date, out,
        description=typed or SENT, transfer_id=link,
        notes=body.notes, reference_no=body.reference_no, payee_id=body.payee_id,
    )
    arrived = await _half(
        ctx, body.arrived, arrived_in, body.date, into,
        description=typed or ARRIVED, transfer_id=link,
    )
    ctx.db.add_all([sent, arrived])
    await ctx.db.flush()
    return sent, arrived


async def create(
    ctx: RequestContext, body: CurrencyTransferCreate
) -> tuple[Transaction, Transaction]:
    halves = await _build(ctx, body)
    for txn in halves:
        await record(
            ctx,
            action="txn.create",
            txn=txn,
            details={
                "date": txn.date.isoformat(),
                "status": txn.status.value,
                **summarize(txn.lines),
            },
        )
    return halves


async def replace(
    ctx: RequestContext, old: tuple[Transaction, Transaction], body: CurrencyTransferCreate
) -> tuple[Transaction, Transaction]:
    """Post the corrected transfer in place of ``old``, whichever half comes first there. The
    caller voids the old halves in the same request."""
    exchange = await ensure_currency_exchange(ctx.db, ctx.household_id)
    # the sending half puts its money into the exchange account
    sending = any(ln.account_id == exchange.id and ln.direction is DR for ln in old[0].lines)
    if not sending:
        old = (old[1], old[0])
    new = await _build(ctx, body)
    # A transfer entered the wrong way round: each old half is replaced by the new one in its own
    # project, so nothing of one project's entry (its receipt, its id) moves into the other.
    straight = sum(a.project_id == b.project_id for a, b in zip(old, new, strict=True))
    crossed = sum(a.project_id == b.project_id for a, b in zip(old, reversed(new), strict=True))
    turned = crossed > straight
    pairs = list(zip(old, reversed(new) if turned else new, strict=True))
    for i, (before, after) in enumerate(pairs):
        after.replaces_id = before.id
        moved = before.project_id != after.project_id
        # moved on purpose to a third project: the receipt goes along, as in an ordinary correction
        if not moved or (not turned and after.project_id != old[1 - i].project_id):
            att.copy_attachment_fields(before, after)
    await ctx.db.flush()
    for before, after in pairs:
        await record(
            ctx,
            action="txn.correct",
            txn=before,
            details={"replaced_by": str(after.id), "reason": "corrected"},
        )
        await record(
            ctx,
            action="txn.correct",
            txn=after,
            details={"replaces": str(before.id), **summarize(after.lines)},
        )
    return new
