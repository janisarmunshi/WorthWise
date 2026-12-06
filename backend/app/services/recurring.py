"""Making the entries that recurring schedules are due to create.

``generate`` is used from a request (on the caller's session) and from the background loop (on a
session scoped to one household), so it only needs a ``RequestContext`` and never an HTTP request.
An occurrence that cannot be posted (a missing exchange rate, an account that no longer accepts
postings) is saved as a draft that says why; one that cannot even be saved leaves the schedule
where it is, with the reason on it, and is tried again on the next run.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, text, update

from app.api.deps import RequestContext
from app.models.enums import TransactionStatus
from app.models.recurring_entry import RecurringEntry
from app.models.transaction import Transaction
from app.schemas.recurring import RunResult
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.recurrence import occurrence, upcoming

log = logging.getLogger(__name__)

# Most occurrences made for one schedule in one run (a daily entry after months away).
MAX_PER_RUN = 400


def is_finished(entry: RecurringEntry) -> bool:
    return entry.next_due is None


def status_of(entry: RecurringEntry) -> str:
    if entry.next_due is None:
        return "finished"
    if not entry.active:
        return "paused"
    return "attention" if entry.last_error else "active"


def upcoming_dates(entry: RecurringEntry, count: int = 3) -> list[date]:
    if entry.next_due is None:
        return []
    remaining = None if entry.max_count is None else entry.max_count - entry.generated_count
    return upcoming(
        entry.start_date, entry.frequency, entry.interval, entry.next_index,
        end=entry.end_date, remaining=remaining, count=count,
    )


def settle_next(entry: RecurringEntry) -> None:
    """``next_due`` for ``next_index``, or ``None`` when the end date or count has been reached."""
    if entry.max_count is not None and entry.generated_count >= entry.max_count:
        entry.next_due = None
        return
    due = occurrence(entry.start_date, entry.frequency, entry.interval, entry.next_index)
    entry.next_due = None if entry.end_date is not None and due > entry.end_date else due


def advance(entry: RecurringEntry, due: date) -> None:
    """Mark ``due`` as handled (made or skipped) and move on to the next occurrence."""
    entry.generated_count += 1
    entry.last_due = due
    entry.next_index += 1
    settle_next(entry)
    entry.last_run_at = datetime.now(UTC)
    entry.last_error = None


def _payload(entry: RecurringEntry, due: date, status: TransactionStatus, note: str | None):
    notes = "\n".join(x for x in (entry.notes, note) if x) or None
    return TransactionCreate(
        project_id=entry.project_id,
        date=due,
        currency=entry.currency,
        description=entry.description or entry.name,
        notes=notes,
        payee_id=entry.payee_id,
        status=status,
        lines=[
            TransactionLineInput(
                account_id=uuid.UUID(str(ln["account_id"])),
                direction=ln["direction"],
                amount=Decimal(str(ln["amount"])) if ln.get("amount") is not None else Decimal(0),
                memo=ln.get("memo"),
            )
            for ln in entry.lines
        ],
    )


def _reason(exc: HTTPException) -> str:
    return exc.detail if isinstance(exc.detail, str) else str(exc.detail)


async def _make(ctx: RequestContext, entry: RecurringEntry, due: date) -> tuple[str, str | None]:
    """Create the entry for ``due``: ``("posted"|"drafted", None)`` or ``("failed", reason)``."""
    from app.api.v1.transactions import create_transaction  # the same rules as a typed entry

    wanted = TransactionStatus.posted if entry.mode == "post" else TransactionStatus.draft
    note = (
        "Recurring entry: check the amounts, then post it."
        if wanted is TransactionStatus.draft
        else None
    )
    attempts = [(wanted, note)]
    if wanted is TransactionStatus.posted:
        attempts.append((TransactionStatus.draft, None))  # filled in below with the reason
    reason: str | None = None
    for index, (status, text_note) in enumerate(attempts):
        if index == 1:
            text_note = f"Not posted automatically: {reason} Check it, then post it."
        try:
            async with ctx.db.begin_nested():
                made = await create_transaction(_payload(entry, due, status, text_note), ctx)
                await ctx.db.execute(
                    update(Transaction)
                    .where(Transaction.id == made.id)
                    .values(recurring_entry_id=entry.id, recurring_due=due)
                )
            return ("posted" if status is TransactionStatus.posted else "drafted"), None
        except HTTPException as exc:
            reason = _reason(exc)
            if not reason.endswith((".", "!", "?")):
                reason += "."
    return "failed", reason


async def _already_made(ctx: RequestContext, entry: RecurringEntry, due: date) -> bool:
    found = (
        await ctx.db.execute(
            select(Transaction.id).where(
                Transaction.recurring_entry_id == entry.id, Transaction.recurring_due == due
            )
        )
    ).first()
    return found is not None


async def generate(
    ctx: RequestContext, entry: RecurringEntry, *, today: date | None, limit: int = MAX_PER_RUN
) -> RunResult:
    """Make every occurrence due on or before ``today`` (``today=None``: just the next one)."""
    out = RunResult()
    # one run per schedule at a time, even across server processes
    await ctx.db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": str(entry.id)}
    )
    await ctx.db.refresh(entry)
    for _ in range(limit):
        due = entry.next_due
        if due is None or (today is not None and due > today):
            break
        if await _already_made(ctx, entry, due):
            advance(entry, due)
        else:
            outcome, reason = await _make(ctx, entry, due)
            if outcome == "failed":
                entry.last_error = f"{due.isoformat()}: {reason}"
                entry.last_run_at = datetime.now(UTC)
                out.failed += 1
                break
            advance(entry, due)
            if outcome == "posted":
                out.created += 1
            else:
                out.drafted += 1
        if today is None:
            break
    await ctx.db.flush()
    return out


async def generate_due(ctx: RequestContext, today: date) -> RunResult:
    """Every active schedule of the household that is due."""
    entries = (
        await ctx.db.execute(
            select(RecurringEntry)
            .where(
                RecurringEntry.household_id == ctx.household_id,
                RecurringEntry.active.is_(True),
                RecurringEntry.next_due.is_not(None),
                RecurringEntry.next_due <= today,
            )
            .order_by(RecurringEntry.next_due, RecurringEntry.id)
        )
    ).scalars().all()
    total = RunResult()
    for entry in entries:
        if not ctx.can_access_project(entry.project_id):
            continue
        part = await generate(ctx, entry, today=today)
        total.created += part.created
        total.drafted += part.drafted
        total.failed += part.failed
    return total
