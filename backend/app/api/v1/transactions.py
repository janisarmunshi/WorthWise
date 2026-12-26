"""Transactions: create, list, read, edit drafts, post, void, correct, reverse, history.

Reads are redacted per the caller's shadow visibility for the relevant project. Posted entries are
never edited in place: fix them with Void, Correct (atomic void + replacement) or Reverse.
Lifecycle rules live in ``app.services.txn_lifecycle``; every change is audited in-session.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import ARRAY, any_, bindparam, exists, func, not_, or_, select
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import aliased, selectinload

from app.api.deps import RequestContext, require_any_permission, require_household
from app.models.account import Account
from app.models.audit_log import AuditLog
from app.models.enums import TransactionStatus
from app.models.payee import Payee
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.schemas.transaction import (
    CurrencyTransferCreate,
    CurrencyTransferRead,
    ReverseBody,
    TransactionCreate,
    TransactionHistoryEntry,
    TransactionLineInput,
    TransactionRead,
    TransactionUpdate,
    VoidBody,
)
from app.services import advance as adv
from app.services import attachments as att
from app.services import currency_transfer as transfers
from app.services.currencies import assert_known_currency
from app.services.headings import assert_posting_accounts
from app.services.hidden_amounts import full_lines, open_hidden, sees_no_hidden, session_key
from app.services.ledger_view import descendant_ids
from app.services.reconciliation import assert_not_reconciled
from app.services.txn_audit import record, summarize
from app.services.txn_lifecycle import (
    assert_account_currencies,
    assert_balanced_or_422,
    assert_can_touch_amounts,
    assert_dates_unlocked,
    assert_may_hide,
    assert_not_reversed,
    assert_secondary_even,
    build_lines,
    has_hidden_amounts,
    mirror_lines,
    payee_names,
    project_currency,
    replaced_by_ids,
    require_status,
    reversed_by_ids,
    stamp_project_rate,
    validate_payee,
    void_txn,
)

router = APIRouter(tags=["transactions"])

# Entering, changing and voiding entries: everyone with transaction.create, and auditors
# (transaction.journal) for journal entries without cash lines; see require_entry_rights.
_ENTRY = require_any_permission("transaction.create", "transaction.journal")

_NULLABLE_EDIT_FIELDS = ("description", "counterparty", "reference_no", "notes", "payee_id")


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
        .execution_options(populate_existing=True)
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


async def _project_for_write(
    ctx: RequestContext, project_id: uuid.UUID, account_ids: list[uuid.UUID] | None = None
) -> Project:
    """The active-household project (400 if invalid), with the right to post these lines (403)."""
    project = (
        await ctx.db.execute(
            select(Project).where(
                Project.id == project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    await ctx.require_entry_rights(project.id, account_ids or [])
    return project


async def _check_lines(ctx: RequestContext, lines: list[TransactionLineInput]) -> None:
    await _validate_accounts(ctx, lines)
    await assert_posting_accounts(
        ctx.db, household_id=ctx.household_id, account_ids=[ln.account_id for ln in lines]
    )


async def _read(ctx: RequestContext, txns: list[Transaction]) -> list[TransactionRead]:
    names = await payee_names(ctx, txns)
    replaced = await replaced_by_ids(ctx, txns)
    reversed_ = await reversed_by_ids(ctx, txns)
    others = await transfers.visible_others(ctx, txns)
    advances = await adv.links(ctx, txns)
    origins = await adv.origin_dates(ctx, txns)
    return [
        TransactionRead.from_transaction(
            t,
            can_view_shadow=ctx.can_view_shadow(t.project_id),
            payee_name=names.get(t.payee_id) if t.payee_id else None,
            replaced_by_id=replaced.get(t.id),
            reversed_by_id=reversed_.get(t.id),
            transfer_other=others.get(t.id),
            advance=advances.get(t.id),
            advance_of_date=origins.get(t.id),
        )
        for t in txns
    ]


async def _read_one(ctx: RequestContext, txn: Transaction) -> TransactionRead:
    return (await _read(ctx, [txn]))[0]


def _header_details(txn: Transaction) -> dict:
    return {"date": txn.date.isoformat(), "status": txn.status.value, **summarize(txn.lines)}


@router.post("/transactions", response_model=TransactionRead, status_code=status.HTTP_201_CREATED)
async def create_transaction(
    payload: TransactionCreate,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    await _project_for_write(ctx, payload.project_id, [ln.account_id for ln in payload.lines])
    await _check_lines(ctx, payload.lines)
    await validate_payee(ctx, payload.payee_id)
    # Drafts are checked too: the lock and heading rules hold from the moment of creation.
    await assert_dates_unlocked(ctx, payload.date)
    currency = await assert_known_currency(ctx.db, payload.currency)
    await assert_account_currencies(ctx, [ln.account_id for ln in payload.lines], currency)
    month = None
    if payload.advance_month is not None:
        month = adv.validate_advance_month(payload.date, payload.advance_month)
        await adv.assert_eligible(ctx, [ln.account_id for ln in payload.lines])

    txn = Transaction(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        date=payload.date,
        description=payload.description,
        counterparty=payload.counterparty,
        payee_id=payload.payee_id,
        reference_no=payload.reference_no,
        notes=payload.notes,
        currency=currency,
        status=payload.status,
        entered_by=ctx.user.id,
        advance_month=month,
    )
    lines = build_lines(payload.lines, session_key(ctx.db))
    assert_may_hide(ctx, payload.project_id, lines)
    assert_secondary_even(lines)
    txn.lines.extend(lines)

    # Double-entry: a posted transaction must balance. Drafts may be unbalanced while editing.
    if payload.status is TransactionStatus.posted:
        assert_balanced_or_422(payload.lines)
        await stamp_project_rate(ctx, txn)

    ctx.db.add(txn)
    await ctx.db.flush()
    await record(ctx, action="txn.create", txn=txn, details=_header_details(txn))
    if month is not None and txn.status is TransactionStatus.posted:
        await adv.make_pair(ctx, txn, month)
    return await _read_one(ctx, txn)


async def _read_pair(
    ctx: RequestContext, halves: tuple[Transaction, Transaction]
) -> CurrencyTransferRead:
    sent, arrived = await _read(ctx, list(halves))
    return CurrencyTransferRead(sent=sent, arrived=arrived)


@router.post(
    "/currency-transfers", response_model=CurrencyTransferRead, status_code=status.HTTP_201_CREATED
)
async def create_currency_transfer(
    payload: CurrencyTransferCreate,
    ctx: RequestContext = Depends(_ENTRY),
) -> CurrencyTransferRead:
    """Money sent in one currency and received in another: two linked, posted entries."""
    return await _read_pair(ctx, await transfers.create(ctx, payload))


def _like_pattern(term: str) -> str:
    """``%term%`` with LIKE wildcards in the user's input escaped (escape char backslash)."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def _amount_match(
    ctx: RequestContext, conditions: list, amount_min: Decimal | None, amount_max: Decimal | None
):
    """SQL: the entry has a line whose visible amount is in range.

    The visible amount is the rule the balances use: the full amount where the caller sees it,
    the primary amount elsewhere, so a hidden part can never decide whether an entry matches for
    someone who may not see it. Lines without a hidden part, or seen as primary only, match in
    SQL; split lines the caller sees in full are decrypted here and matched by entry id.
    """
    view = await ctx.balance_view()
    primary = TransactionLine.primary_amount
    sql_match = [
        TransactionLine.transaction_id == Transaction.id,
        or_(not_(full_lines(view)), TransactionLine.hidden_enc.is_(None)),
    ]
    if amount_min is not None:
        sql_match.append(primary >= amount_min)
    if amount_max is not None:
        sql_match.append(primary <= amount_max)

    ids: set[uuid.UUID] = set()
    if not sees_no_hidden(view):
        # The line is aliased: the list's own conditions (the account filter's EXISTS among them)
        # speak of ``TransactionLine`` as "any line of the entry" and must stay uncorrelated here.
        ln = aliased(TransactionLine)
        split = (
            select(ln.transaction_id, ln.id, ln.primary_amount, ln.hidden_enc)
            .join(Transaction, Transaction.id == ln.transaction_id)
            .where(*conditions, ln.hidden_enc.is_not(None), full_lines(view))
        )
        if amount_max is not None:  # the full amount is never below the primary part
            split = split.where(ln.primary_amount <= amount_max)
        key = None
        for txn_id, line_id, part, stored in (await ctx.db.execute(split)).all():
            key = key or session_key(ctx.db)
            full = part + open_hidden(key, line_id, stored)
            above = amount_min is None or full >= amount_min
            if above and (amount_max is None or full <= amount_max):
                ids.add(txn_id)
    found = Transaction.id == any_(
        bindparam("amount_split_ids", value=sorted(ids), type_=ARRAY(PG_UUID(as_uuid=True)))
    )
    return or_(exists().where(*sql_match), found)


@router.get("/transactions", response_model=list[TransactionRead])
async def list_transactions(
    response: Response,
    project_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    account_id: uuid.UUID | None = Query(default=None),
    status_filter: TransactionStatus | None = Query(default=None, alias="status"),
    amount_min: Decimal | None = Query(default=None, ge=0),
    amount_max: Decimal | None = Query(default=None, ge=0),
    limit: int | None = Query(default=None, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: RequestContext = Depends(require_household),
) -> list[TransactionRead]:
    conditions = [
        Transaction.household_id == ctx.household_id,
        Transaction.deleted_at.is_(None),
    ]
    if project_id is not None:
        conditions.append(Transaction.project_id == project_id)
    accessible = ctx.accessible_project_ids()
    if accessible is not None:
        conditions.append(Transaction.project_id.in_(accessible))
    if date_from is not None:
        conditions.append(Transaction.date >= date_from)
    if date_to is not None:
        conditions.append(Transaction.date <= date_to)
    if status_filter is not None:
        conditions.append(Transaction.status == status_filter)
    # every word must match somewhere, in any order ("rent kofi" finds "Kofi rent"), as global search does
    for word in (q or "").split():
        pattern = _like_pattern(word)
        conditions.append(
            or_(
                Transaction.description.ilike(pattern, escape="\\"),
                Transaction.notes.ilike(pattern, escape="\\"),
                Transaction.reference_no.ilike(pattern, escape="\\"),
                Transaction.counterparty.ilike(pattern, escape="\\"),
                Transaction.payee_id.in_(
                    select(Payee.id).where(
                        Payee.household_id == ctx.household_id,
                        Payee.name.ilike(pattern, escape="\\"),
                    )
                ),
            )
        )
    if account_id is not None:
        tree = list(
            (await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id)))
            .scalars()
            .all()
        )
        conditions.append(
            exists().where(
                TransactionLine.transaction_id == Transaction.id,
                TransactionLine.account_id.in_(descendant_ids(tree, account_id)),
            )
        )
    if amount_min is not None or amount_max is not None:
        conditions.append(await _amount_match(ctx, conditions, amount_min, amount_max))

    total = (
        await ctx.db.execute(select(func.count()).select_from(Transaction).where(*conditions))
    ).scalar_one()
    response.headers["X-Total-Count"] = str(total)

    stmt = (
        select(Transaction)
        .where(*conditions)
        .options(selectinload(Transaction.lines))
        .order_by(Transaction.date.desc(), Transaction.created_at.desc(), Transaction.id)
        .offset(offset)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    result = await ctx.db.execute(stmt)
    return await _read(ctx, list(result.scalars().all()))


@router.get("/transactions/{txn_id}", response_model=TransactionRead)
async def read_transaction(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(require_household),
) -> TransactionRead:
    return await _read_one(ctx, await _load_transaction(ctx, txn_id))


@router.get("/transactions/{txn_id}/history", response_model=list[TransactionHistoryEntry])
async def transaction_history(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(require_household),
) -> list[TransactionHistoryEntry]:
    txn = await _load_transaction(ctx, txn_id)
    rows = await ctx.db.execute(
        select(AuditLog)
        .where(AuditLog.transaction_id == txn.id, AuditLog.household_id == ctx.household_id)
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return [
        TransactionHistoryEntry(
            action=r.action, actor_sub=r.actor_sub, created_at=r.created_at, details=r.details
        )
        for r in rows.scalars().all()
    ]


@router.patch("/transactions/{txn_id}", response_model=TransactionRead)
async def edit_transaction(
    txn_id: uuid.UUID,
    payload: TransactionUpdate,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    new_lines = [ln.account_id for ln in payload.lines] if payload.lines is not None else []
    await ctx.require_entry_rights(txn.project_id, [ln.account_id for ln in txn.lines] + new_lines)
    require_status(txn, TransactionStatus.draft, detail="only drafts can be edited")
    assert_can_touch_amounts(ctx, txn)

    changes = payload.model_dump(exclude_unset=True)
    new_date = changes.get("date") or txn.date
    await assert_dates_unlocked(ctx, txn.date, new_date)
    if changes.get("project_id") is not None:
        await _project_for_write(
            ctx, changes["project_id"], [ln.account_id for ln in txn.lines] + new_lines
        )
    if "payee_id" in changes:
        await validate_payee(ctx, changes["payee_id"])
    if payload.lines is not None:
        await _check_lines(ctx, payload.lines)

    for field in ("project_id", "date", *_NULLABLE_EDIT_FIELDS):
        if field in changes and (changes[field] is not None or field in _NULLABLE_EDIT_FIELDS):
            setattr(txn, field, changes[field])
    if changes.get("currency"):
        txn.currency = await assert_known_currency(ctx.db, changes["currency"])
    if payload.lines is not None:
        lines = build_lines(payload.lines, session_key(ctx.db))
        assert_may_hide(ctx, txn.project_id, lines)
        assert_secondary_even(lines)
        txn.lines = lines
    await assert_account_currencies(ctx, [ln.account_id for ln in txn.lines], txn.currency)
    if "advance_month" in changes:
        txn.advance_month = changes["advance_month"]
    if txn.advance_month is not None:
        txn.advance_month = adv.validate_advance_month(txn.date, txn.advance_month)
        await adv.assert_eligible(ctx, [ln.account_id for ln in txn.lines])
    txn.project_rate = None  # a draft has none; posting looks it up
    await ctx.db.flush()

    details: dict = {"changed": sorted(changes)}
    if payload.lines is not None:
        details |= summarize(txn.lines)
    await record(ctx, action="txn.edit", txn=txn, details=details)
    return await _read_one(ctx, txn)


@router.post("/transactions/{txn_id}/post", response_model=TransactionRead)
async def post_transaction(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    # one post at a time per entry: posting a draft advance twice at once must make one clearing entry
    await ctx.db.execute(
        select(Transaction.id)
        .where(Transaction.id == txn_id, Transaction.household_id == ctx.household_id)
        .with_for_update()
    )
    txn = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(txn.project_id, [ln.account_id for ln in txn.lines])
    # Before the balance check: its error carries totals the caller may not see.
    assert_can_touch_amounts(ctx, txn)
    # a draft saved before the rule may still have uneven secondary parts
    assert_secondary_even(txn.lines)
    if txn.status is TransactionStatus.void:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="cannot post a void txn")
    assert_balanced_or_422(txn.lines)
    await assert_dates_unlocked(ctx, txn.date)
    await assert_posting_accounts(
        ctx.db, household_id=ctx.household_id, account_ids=[ln.account_id for ln in txn.lines]
    )
    # Re-posting a posted entry must not look the rate up again.
    was_draft = txn.status is TransactionStatus.draft
    if was_draft:
        await assert_account_currencies(ctx, [ln.account_id for ln in txn.lines], txn.currency)
        await stamp_project_rate(ctx, txn)
    txn.status = TransactionStatus.posted
    await ctx.db.flush()
    if was_draft and txn.advance_month is not None:
        await adv.make_pair(ctx, txn, txn.advance_month)
    await record(ctx, action="txn.post", txn=txn, details=_header_details(txn))
    return await _read_one(ctx, txn)


@router.post("/transactions/{txn_id}/void", response_model=TransactionRead)
async def void_transaction(
    txn_id: uuid.UUID,
    body: VoidBody,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(txn.project_id, [ln.account_id for ln in txn.lines])
    adv.assert_not_clearing(txn)
    other = await transfers.other_half_to_change(ctx, txn)
    # the reason was typed for this entry; the other half may have readers who can't open this one
    halves = [(txn, body.reason)]
    if other is not None:
        halves.append((other, transfers.OTHER_VOIDED))
    clearing = await adv.clearing_of(ctx, txn)
    if clearing is not None:
        halves.append((clearing, "its advance was voided"))
    for half, _ in halves:
        require_status(
            half,
            TransactionStatus.draft,
            TransactionStatus.posted,
            detail="transaction is already void",
        )
        assert_can_touch_amounts(ctx, half)
        await assert_not_reversed(ctx, half)
        await assert_not_reconciled(ctx, half)
        await assert_dates_unlocked(ctx, half.date)
    for half, reason in halves:
        void_txn(ctx, half, reason)
        await ctx.db.flush()
        await record(ctx, action="txn.void", txn=half, details={"reason": reason})
    return await _read_one(ctx, txn)


@router.post(
    "/transactions/{txn_id}/correct",
    response_model=TransactionRead,
    status_code=status.HTTP_201_CREATED,
)
async def correct_transaction(
    txn_id: uuid.UUID,
    payload: TransactionCreate,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    """Atomically void the original ("corrected") and post the replacement."""
    orig = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(orig.project_id, [ln.account_id for ln in orig.lines])
    adv.assert_not_clearing(orig)
    if orig.transfer_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this entry is part of a transfer between currencies; correct the whole transfer",
        )
    require_status(orig, TransactionStatus.posted, detail="only posted entries can be corrected")
    if orig.reversal_of_id is not None:
        # Ruling R15: the replacement would not be a reversal, so the original would count again.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="void the reversal and reverse again"
        )
    assert_can_touch_amounts(ctx, orig)
    await assert_not_reversed(ctx, orig)
    await assert_not_reconciled(ctx, orig)
    old_clearing = await adv.clearing_of(ctx, orig)
    if old_clearing is not None:
        # the same checks as voiding it
        require_status(old_clearing, TransactionStatus.posted, detail="only posted entries can be corrected")
        assert_can_touch_amounts(ctx, old_clearing)
        await assert_not_reversed(ctx, old_clearing)
        await assert_not_reconciled(ctx, old_clearing)
        await assert_dates_unlocked(ctx, old_clearing.date)
    if payload.status is not TransactionStatus.posted:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="a correction is always posted",
        )
    await _project_for_write(ctx, payload.project_id, [ln.account_id for ln in payload.lines])
    await _check_lines(ctx, payload.lines)
    await validate_payee(ctx, payload.payee_id)
    await assert_dates_unlocked(ctx, orig.date, payload.date)
    assert_balanced_or_422(payload.lines)
    currency = await assert_known_currency(ctx.db, payload.currency)
    await assert_account_currencies(ctx, [ln.account_id for ln in payload.lines], currency)
    month = None
    if payload.advance_month is not None:
        month = adv.validate_advance_month(payload.date, payload.advance_month)
        await adv.assert_eligible(ctx, [ln.account_id for ln in payload.lines], is_opening=orig.is_opening)

    new = Transaction(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        date=payload.date,
        description=payload.description,
        counterparty=payload.counterparty,
        payee_id=payload.payee_id,
        reference_no=payload.reference_no,
        notes=payload.notes,
        currency=currency,
        status=TransactionStatus.posted,
        entered_by=ctx.user.id,
        replaces_id=orig.id,
        # Ruling R7: correcting an opening entry yields the new opening entry.
        is_opening=orig.is_opening,
    )
    lines = build_lines(payload.lines, session_key(ctx.db))
    assert_may_hide(ctx, new.project_id, lines)
    assert_secondary_even(lines)
    new.lines.extend(lines)
    if not has_hidden_amounts(orig) or has_hidden_amounts(new):
        # a split entry's receipt usually shows the full total; it stays on the original
        att.copy_attachment_fields(orig, new)
    await stamp_project_rate(ctx, new)
    void_txn(ctx, orig, "corrected")
    if old_clearing is not None:
        void_txn(ctx, old_clearing, "corrected")
    ctx.db.add(new)
    await ctx.db.flush()
    await record(
        ctx,
        action="txn.correct",
        txn=orig,
        details={"replaced_by": str(new.id), "reason": "corrected"},
    )
    await record(
        ctx,
        action="txn.correct",
        txn=new,
        details={"replaces": str(orig.id), **summarize(new.lines)},
    )
    if old_clearing is not None:
        await record(
            ctx,
            action="txn.correct",
            txn=old_clearing,
            details={"replaced_by": str(new.id), "reason": "its advance was corrected"},
        )
    if month is not None:
        await adv.make_pair(ctx, new, month)
    return await _read_one(ctx, new)


@router.post(
    "/transactions/{txn_id}/correct-transfer",
    response_model=CurrencyTransferRead,
    status_code=status.HTTP_201_CREATED,
)
async def correct_currency_transfer(
    txn_id: uuid.UUID,
    payload: CurrencyTransferCreate,
    ctx: RequestContext = Depends(_ENTRY),
) -> CurrencyTransferRead:
    """Void both halves and post the corrected transfer, all in one step (from either half)."""
    orig = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(orig.project_id, [ln.account_id for ln in orig.lines])
    other = await transfers.other_half_to_change(ctx, orig)
    if other is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="this is not a transfer between currencies"
        )
    for half in (orig, other):
        require_status(half, TransactionStatus.posted, detail="only posted entries can be corrected")
        if half.reversal_of_id is not None:  # Ruling R15, as for an ordinary entry
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="void the reversal and reverse again"
            )
        assert_can_touch_amounts(ctx, half)
        await assert_not_reversed(ctx, half)
        await assert_not_reconciled(ctx, half)
        await assert_dates_unlocked(ctx, half.date)
    new = await transfers.replace(ctx, (orig, other), payload)
    for half in (orig, other):
        void_txn(ctx, half, "corrected")
    await ctx.db.flush()
    return await _read_pair(ctx, new)


@router.post(
    "/transactions/{txn_id}/reverse",
    response_model=TransactionRead,
    status_code=status.HTTP_201_CREATED,
)
async def reverse_transaction(
    txn_id: uuid.UUID,
    body: ReverseBody | None = None,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    orig = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(orig.project_id, [ln.account_id for ln in orig.lines])
    adv.assert_not_clearing(orig)
    other = await transfers.other_half_to_change(ctx, orig)
    halves = [orig] if other is None else [orig, other]
    for half in halves:
        await _assert_reversible(ctx, half)
    rev_date = (body.date if body else None) or date.today()
    # Only the reversal's own date is checked: this is the supported fix for a locked period.
    await assert_dates_unlocked(ctx, rev_date)
    clearing = await adv.clearing_of(ctx, orig)
    if clearing is not None:
        await _assert_reversible(ctx, clearing)
        # never earlier than the clearing entry, so the income or spending never lands in a month
        # it did not belong to
        clearing_rev_date = max(rev_date, clearing.date)
        await assert_dates_unlocked(ctx, clearing_rev_date)
        rev = await _post_reversal(ctx, orig, rev_date, None)
        rev.advance_month = orig.advance_month
        clearing_rev = await _post_reversal(ctx, clearing, clearing_rev_date, None)
        clearing_rev.advance_of_id = rev.id
        await ctx.db.flush()
        return await _read_one(ctx, rev)
    # the two reversals are a linked pair of their own: voiding one voids both
    link = uuid.uuid4() if other is not None else None
    made = [await _post_reversal(ctx, half, rev_date, link) for half in halves]
    return await _read_one(ctx, made[0])


async def _assert_reversible(ctx: RequestContext, orig: Transaction) -> None:
    require_status(orig, TransactionStatus.posted, detail="only posted entries can be reversed")
    # Ruling R16 (user decision): Reverse of an entry with hidden amounts needs shadow visibility.
    assert_can_touch_amounts(ctx, orig)
    # Ruling R5: no heading-account check here. A reversal only nets out an existing posting, and
    # blocking it would leave entries on accounts that have since become headings unfixable.
    # The accounts must still belong to this household.
    await _validate_accounts(ctx, orig.lines)
    already = (
        await ctx.db.execute(
            select(Transaction.id).where(
                Transaction.reversal_of_id == orig.id,
                Transaction.status == TransactionStatus.posted,
                Transaction.deleted_at.is_(None),
            )
        )
    ).first()
    if already is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="this entry has already been reversed"
        )


async def _post_reversal(
    ctx: RequestContext, orig: Transaction, rev_date: date, transfer_id: uuid.UUID | None
) -> Transaction:
    rev = Transaction(
        household_id=ctx.household_id,
        project_id=orig.project_id,
        date=rev_date,
        description=f"Reversal of: {orig.description or ''}",
        counterparty=orig.counterparty,
        payee_id=orig.payee_id,
        reference_no=orig.reference_no,
        currency=orig.currency,
        status=TransactionStatus.posted,
        entered_by=ctx.user.id,
        reversal_of_id=orig.id,
        # Ruling R7: reversing an opening entry nets the opening balance to 0.
        is_opening=orig.is_opening,
        transfer_id=transfer_id,
    )
    rev.lines.extend(mirror_lines(orig, session_key(ctx.db)))
    # A reversal cancels its original exactly, so it carries the same rate. An older original
    # without one is converted at its own date, which is what reports use for it.
    if orig.project_rate is not None:
        rev.project_rate = orig.project_rate
    elif orig.currency != await project_currency(ctx, orig.project_id):
        await stamp_project_rate(ctx, rev, rate_date=orig.date)
    ctx.db.add(rev)
    await ctx.db.flush()
    await record(
        ctx,
        action="txn.reverse",
        txn=orig,
        details={"reversed_by": str(rev.id), "date": rev_date.isoformat()},
    )
    await record(
        ctx,
        action="txn.reverse",
        txn=rev,
        details={"reversal_of": str(orig.id), **summarize(rev.lines)},
    )
    return rev


# --- receipt attachments ------------------------------------------------------------------------


async def _assert_attachment_editable(ctx: RequestContext, txn: Transaction) -> None:
    """Ruling R13: a void or locked entry's receipt is frozen (attach to its fix instead)."""
    if txn.status is TransactionStatus.void:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="transaction is void")
    await assert_dates_unlocked(ctx, txn.date)


@router.post("/transactions/{txn_id}/attachment", response_model=TransactionRead)
async def upload_attachment(
    txn_id: uuid.UUID,
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(txn.project_id, [ln.account_id for ln in txn.lines])
    assert_can_touch_amounts(ctx, txn)
    await _assert_attachment_editable(ctx, txn)
    key, ctype, size = await att.store_upload(ctx.household_id, file)
    txn.attachment_url = key
    txn.attachment_name = att.sanitize_filename(file.filename)
    txn.attachment_type = ctype
    await ctx.db.flush()
    await record(
        ctx,
        action="txn.attachment",
        txn=txn,
        details={"name": txn.attachment_name, "type": ctype, "size": size, "key": key},
    )
    return await _read_one(ctx, txn)


@router.get("/transactions/{txn_id}/attachment")
async def download_attachment(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(require_household),
) -> FileResponse:
    txn = await _load_transaction(ctx, txn_id)
    # a receipt usually shows the full total
    assert_can_touch_amounts(ctx, txn)
    path = att.resolve(txn.attachment_url) if txn.attachment_url else None
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no attachment")
    return FileResponse(
        path,
        media_type=txn.attachment_type or "application/octet-stream",
        headers={
            "Content-Disposition": att.content_disposition(txn.attachment_name),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/transactions/{txn_id}/attachment", response_model=TransactionRead)
async def delete_attachment(
    txn_id: uuid.UUID,
    ctx: RequestContext = Depends(_ENTRY),
) -> TransactionRead:
    txn = await _load_transaction(ctx, txn_id)
    await ctx.require_entry_rights(txn.project_id, [ln.account_id for ln in txn.lines])
    assert_can_touch_amounts(ctx, txn)
    if not txn.attachment_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no attachment")
    await _assert_attachment_editable(ctx, txn)
    details = {
        "name": txn.attachment_name, "type": txn.attachment_type, "key": txn.attachment_url
    }
    # Unlink only: the file stays on disk (spec 9.8), since a corrected twin may share the key.
    txn.attachment_url = txn.attachment_name = txn.attachment_type = None
    await ctx.db.flush()
    await record(ctx, action="txn.attachment_remove", txn=txn, details=details)
    return await _read_one(ctx, txn)
