"""Recurring entries: transactions that repeat on a schedule."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_permission
from app.api.v1.templates import AMOUNTS_REFUSED, HIDDEN_TEMPLATE, _check_lines, _check_project, _dump_lines
from app.models.recurring_entry import RecurringEntry
from app.schemas.recurring import RecurringIn, RecurringRead, RecurringUpdate, RunResult
from app.schemas.template import TemplateLine
from app.services.currencies import assert_known_currency
from app.services.recurrence import first_index_after
from app.services.recurring import (
    advance,
    generate,
    generate_due,
    settle_next,
    status_of,
    upcoming_dates,
)
from app.services.txn_lifecycle import assert_account_currencies, validate_payee

router = APIRouter(tags=["recurring"])


def _today() -> date:
    return date.today()


async def _get(ctx: RequestContext, entry_id: uuid.UUID) -> RecurringEntry:
    entry = (
        await ctx.db.execute(
            select(RecurringEntry).where(
                RecurringEntry.id == entry_id, RecurringEntry.household_id == ctx.household_id
            )
        )
    ).scalar_one_or_none()
    if entry is None or not ctx.can_access_project(entry.project_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="recurring entry not found")
    return entry


def _read(ctx: RequestContext, entry: RecurringEntry) -> RecurringRead:
    lines = [TemplateLine(**ln) for ln in entry.lines]
    if not ctx.sees_full_amounts(entry.project_id):
        lines = [ln.model_copy(update={"amount": None}) for ln in lines]
    return RecurringRead(
        id=entry.id, name=entry.name, project_id=entry.project_id, currency=entry.currency,
        description=entry.description, notes=entry.notes, payee_id=entry.payee_id, lines=lines,
        mode=entry.mode, kind=entry.kind, next_index=entry.next_index, frequency=entry.frequency, interval=entry.interval,
        start_date=entry.start_date, end_date=entry.end_date, max_count=entry.max_count,
        active=entry.active, next_due=entry.next_due, last_due=entry.last_due,
        generated_count=entry.generated_count, last_run_at=entry.last_run_at,
        last_error=entry.last_error, upcoming=upcoming_dates(entry), status=status_of(entry),
    )


def _check_amounts(ctx: RequestContext, project_id: uuid.UUID, mode: str, lines: list[TemplateLine]) -> None:
    given = [ln for ln in lines if ln.amount is not None]
    if given and not ctx.sees_full_amounts(project_id):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=AMOUNTS_REFUSED)
    if mode != "post":
        return
    if len(given) != len(lines) or any(ln.amount == 0 for ln in lines):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Posting automatically needs an amount on every line. "
            "Choose 'draft for review' if the amount changes each time.",
        )
    debit = sum((ln.amount for ln in lines if ln.direction.value == "debit"), Decimal(0))
    credit = sum((ln.amount for ln in lines if ln.direction.value == "credit"), Decimal(0))
    if debit != credit:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Debits and credits must be equal."
        )


async def _validate(ctx: RequestContext, project_id, currency, payee_id, lines, mode) -> str:
    await _check_project(ctx, project_id)
    await validate_payee(ctx, payee_id)
    await _check_lines(ctx, lines)
    code = await assert_known_currency(ctx.db, currency)
    await assert_account_currencies(ctx, [ln.account_id for ln in lines], code)
    _check_amounts(ctx, project_id, mode, lines)
    return code


@router.get("/recurring", response_model=list[RecurringRead])
async def list_recurring(
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> list[RecurringRead]:
    rows = (
        await ctx.db.execute(
            select(RecurringEntry)
            .where(RecurringEntry.household_id == ctx.household_id)
            .order_by(RecurringEntry.next_due.asc().nulls_last(), RecurringEntry.name)
        )
    ).scalars().all()
    return [_read(ctx, e) for e in rows if ctx.can_access_project(e.project_id)]


@router.post("/recurring", response_model=RecurringRead, status_code=status.HTTP_201_CREATED)
async def create_recurring(
    payload: RecurringIn,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RecurringRead:
    currency = await _validate(
        ctx, payload.project_id, payload.currency, payload.payee_id, payload.lines, payload.mode
    )
    entry = RecurringEntry(
        household_id=ctx.household_id, project_id=payload.project_id, name=payload.name,
        description=payload.description, notes=payload.notes, payee_id=payload.payee_id,
        currency=currency, lines=_dump_lines(payload.lines), mode=payload.mode, kind=payload.kind,
        frequency=payload.frequency, interval=payload.interval, start_date=payload.start_date,
        end_date=payload.end_date, max_count=payload.max_count, active=True, next_index=0,
        generated_count=0, created_by=ctx.user.id,
    )
    settle_next(entry)
    ctx.db.add(entry)
    await ctx.db.flush()
    # An entry that starts today or earlier is made now, so "salary from the 1st" does not wait.
    await generate(ctx, entry, today=_today())
    return _read(ctx, entry)


@router.patch("/recurring/{entry_id}", response_model=RecurringRead)
async def update_recurring(
    entry_id: uuid.UUID,
    payload: RecurringUpdate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RecurringRead:
    entry = await _get(ctx, entry_id)
    ctx.require_project_write(entry.project_id)
    data = payload.model_dump(exclude_unset=True)
    if any(ln.get("amount") is not None for ln in entry.lines) and not ctx.sees_full_amounts(entry.project_id):
        if {"lines", "project_id"} & data.keys():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=HIDDEN_TEMPLATE)

    project_id = data.get("project_id") or entry.project_id
    lines = payload.lines if payload.lines is not None else [TemplateLine(**ln) for ln in entry.lines]
    mode = data.get("mode") or entry.mode
    if {"project_id", "currency", "payee_id", "lines", "mode"} & data.keys():
        entry.currency = await _validate(
            ctx, project_id, data.get("currency") or entry.currency,
            data["payee_id"] if "payee_id" in data else entry.payee_id, lines, mode,
        )
        entry.project_id, entry.mode = project_id, mode
        if payload.lines is not None:
            entry.lines = _dump_lines(lines)
        if "payee_id" in data:
            entry.payee_id = payload.payee_id
    for key in ("name", "description", "notes", "kind"):
        if key in data and data[key] is not None or key in ("description", "notes") and key in data:
            setattr(entry, key, data[key])

    schedule = {"frequency", "interval", "start_date"} & data.keys()
    for key in ("frequency", "interval", "start_date", "end_date", "max_count"):
        if key in data:
            setattr(entry, key, data[key])
    if entry.end_date is not None and entry.end_date < entry.start_date:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="the end date is before the start date")
    if schedule:
        # a new rhythm carries on after the last date that was handled
        entry.next_index = first_index_after(entry.start_date, entry.frequency, entry.interval, entry.last_due)
    if schedule or {"end_date", "max_count"} & data.keys():
        settle_next(entry)
    if "active" in data and payload.active is not None:
        entry.active = payload.active
        if payload.active:
            entry.last_error = None
    await ctx.db.flush()
    return _read(ctx, entry)


@router.delete("/recurring/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recurring(
    entry_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> Response:
    entry = await _get(ctx, entry_id)
    ctx.require_project_write(entry.project_id)
    await ctx.db.delete(entry)  # entries already made stay, no longer tied to it
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/recurring/run-due", response_model=RunResult)
async def run_due(
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RunResult:
    """Make every entry that has come due (also done by the server every few minutes)."""
    return await generate_due(ctx, _today())


@router.post("/recurring/{entry_id}/run", response_model=RecurringRead)
async def run_next(
    entry_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RecurringRead:
    """Make the next occurrence now, even before its date."""
    entry = await _get(ctx, entry_id)
    ctx.require_project_write(entry.project_id)
    if entry.next_due is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this schedule has finished")
    await generate(ctx, entry, today=None)
    return _read(ctx, entry)


@router.post("/recurring/{entry_id}/skip", response_model=RecurringRead)
async def skip_next(
    entry_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RecurringRead:
    """Leave the next occurrence out and carry on with the one after."""
    entry = await _get(ctx, entry_id)
    ctx.require_project_write(entry.project_id)
    if entry.next_due is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this schedule has finished")
    advance(entry, entry.next_due)
    await ctx.db.flush()
    return _read(ctx, entry)
