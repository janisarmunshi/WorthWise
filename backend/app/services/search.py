"""Global search: one query over every kind of record, each kind seen through its own screen's rule.

Each finder reuses the visibility check of the record's own list endpoint (project access in SQL
for entries; the list's ``_visible`` / ``recurring_visible`` for the rest), so search can never
show more than the screens do. Groups hold up to ``LIMIT`` hits, newest first; ``more`` is true
only when one more *visible* record exists, so it never hints at records the caller can't open.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext
from app.api.v1 import holdings as holdings_api
from app.api.v1 import lendings as lendings_api
from app.api.v1 import loans as loans_api
from app.api.v1.recurring import recurring_visible
from app.api.v1.transactions import _amount_match, _like_pattern, _read
from app.models.enums import EntryDirection
from app.models.holding import Holding, HoldingTrade
from app.models.lending import Lending, LendingEntry
from app.models.loan import Loan
from app.models.payee import Payee
from app.models.project import Project
from app.models.recurring_entry import RecurringEntry
from app.models.transaction import Transaction
from app.schemas.search import KINDS, SearchGroup, SearchHit, SearchResponse
from app.services.search_query import SearchQuery, amount_bounds

LIMIT = 8
BATCH = 50
NEWEST_FOR_AMOUNT_ONLY = 5000

T = TypeVar("T")


def take_visible(rows: Sequence[T], visible: Callable[[T], bool], limit: int = LIMIT) -> tuple[list[T], bool]:
    """The first ``limit`` visible rows, and whether one more visible row exists."""
    shown: list[T] = []
    for row in rows:
        if visible(row):
            if len(shown) == limit:
                return shown, True
            shown.append(row)
    return shown, False


async def _visible_rows(ctx: RequestContext, stmt, visible: Callable[[Any], bool]) -> tuple[list[Any], bool]:
    """Runs ``stmt`` (already ordered newest first) in batches until 9 visible rows or the end."""
    found: list[Any] = []
    offset = 0
    while True:
        batch = (await ctx.db.execute(stmt.limit(BATCH).offset(offset))).all()
        found.extend(row for row in batch if visible(row[0]))
        if len(found) > LIMIT or len(batch) < BATCH:
            break
        offset += BATCH
    return found[:LIMIT], len(found) > LIMIT


def _words(q: SearchQuery, fields: Callable[[str], list]) -> list:
    """Every word must match one of the kind's fields (escaped ILIKE, case-insensitive)."""
    return [or_(*fields(_like_pattern(w))) for w in q.words]


def _like(column, pattern: str):
    return column.ilike(pattern, escape="\\")


def _payee_named(ctx: RequestContext, column, pattern: str):
    return column.in_(
        select(Payee.id).where(Payee.household_id == ctx.household_id, _like(Payee.name, pattern))
    )


async def _transactions(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    conds: list = [Transaction.household_id == ctx.household_id, Transaction.deleted_at.is_(None)]
    accessible = ctx.accessible_project_ids()
    if accessible is not None:
        conds.append(Transaction.project_id.in_(accessible))
    conds += _words(q, lambda p: [
        _like(Transaction.description, p), _like(Transaction.notes, p), _like(Transaction.reference_no, p),
        _like(Transaction.counterparty, p), _payee_named(ctx, Transaction.payee_id, p),
    ])
    if q.amount is not None:
        if not q.words:  # amount only: look at the newest entries, so the check stays quick
            newest = (
                select(Transaction.id).where(*conds)
                .order_by(Transaction.date.desc(), Transaction.created_at.desc()).limit(NEWEST_FOR_AMOUNT_ONLY)
            )
            conds.append(Transaction.id.in_(newest.scalar_subquery()))
        low, high = amount_bounds(q.amount)
        conds.append(await _amount_match(ctx, list(conds), low, high))
    rows = (
        await ctx.db.execute(
            select(Transaction).where(*conds).options(selectinload(Transaction.lines))
            .order_by(Transaction.date.desc(), Transaction.created_at.desc(), Transaction.id)
            .limit(LIMIT + 1)
        )
    ).scalars().all()
    reads = await _read(ctx, list(rows[:LIMIT]))
    hits = [
        SearchHit(
            kind="transactions", id=t.id,
            title=t.description or t.payee_name or t.counterparty or "Entry",
            subtitle=t.payee_name or t.counterparty or "",
            project_name=projects.get(t.project_id), date=t.date, currency=t.currency,
            amount=sum((ln.amount for ln in t.lines if ln.direction == EntryDirection.debit), Decimal(0)),
            status=t.status.value,
        )
        for t in reads
    ]
    return SearchGroup(kind="transactions", hits=hits, more=len(rows) > LIMIT)


def _between(column, low: Decimal, high: Decimal):
    return and_(column >= low, column <= high)


async def _loans(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    conds: list = [Loan.household_id == ctx.household_id]
    conds += _words(q, lambda p: [_like(Loan.name, p), _like(Loan.lender, p)])
    if q.amount is not None:
        low, high = amount_bounds(q.amount)
        conds.append(or_(_between(Loan.principal, low, high), _between(Loan.emi, low, high)))
    stmt = select(Loan).where(*conds).order_by(Loan.first_due.desc(), Loan.created_at.desc(), Loan.id)
    rows, more = await _visible_rows(ctx, stmt, lambda r: loans_api._visible(ctx, r))
    hits = [
        SearchHit(kind="loans", id=r.id, title=r.name, subtitle=r.lender or "", project_name=projects.get(r.project_id),
                  date=r.first_due, amount=r.principal, currency=r.currency)
        for (r,) in rows
    ]
    return SearchGroup(kind="loans", hits=hits, more=more)


async def _lendings(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    conds: list = [Lending.household_id == ctx.household_id]
    conds += _words(q, lambda p: [_like(Lending.person, p), _like(Lending.notes, p)])
    if q.amount is not None:
        low, high = amount_bounds(q.amount)
        conds.append(exists().where(LendingEntry.lending_id == Lending.id, _between(LendingEntry.principal, low, high)))
    lent = select(func.max(LendingEntry.principal)).where(LendingEntry.lending_id == Lending.id).scalar_subquery()
    stmt = select(Lending, lent).where(*conds).order_by(Lending.lent_on.desc(), Lending.created_at.desc(), Lending.id)
    rows, more = await _visible_rows(ctx, stmt, lambda r: lendings_api._visible(ctx, r))
    hits = [
        SearchHit(kind="lendings", id=r.id, title=r.person, subtitle=r.notes or "", project_name=projects.get(r.project_id),
                  date=r.lent_on, amount=amount, currency=r.currency)
        for r, amount in rows
    ]
    return SearchGroup(kind="lendings", hits=hits, more=more)


def _line_amounts(e: RecurringEntry) -> list[Decimal]:
    out = []
    for line in e.lines or []:
        try:
            if line.get("amount") not in (None, ""):
                out.append(Decimal(str(line["amount"])))
        except (InvalidOperation, AttributeError):
            continue
    return out


async def _recurring(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    conds: list = [RecurringEntry.household_id == ctx.household_id]
    conds += _words(q, lambda p: [
        _like(RecurringEntry.name, p), _like(RecurringEntry.description, p), _like(RecurringEntry.notes, p),
        _payee_named(ctx, RecurringEntry.payee_id, p),
    ])
    near = None
    if q.amount is not None:  # amounts live inside the entry's lines; recurring entries are few
        low, high = amount_bounds(q.amount)
        near = lambda e: any(low <= a <= high for a in _line_amounts(e))  # noqa: E731
    stmt = select(RecurringEntry).where(*conds).order_by(
        RecurringEntry.start_date.desc(), RecurringEntry.created_at.desc(), RecurringEntry.id
    )
    rows, more = await _visible_rows(ctx, stmt, lambda e: recurring_visible(ctx, e) and (near is None or near(e)))
    hits = [
        SearchHit(kind="recurring", id=e.id, title=e.name, subtitle=e.description or "",
                  project_name=projects.get(e.project_id), date=e.next_due,
                  amount=max(_line_amounts(e), default=None), currency=e.currency)
        for (e,) in rows
    ]
    return SearchGroup(kind="recurring", hits=hits, more=more)


async def _holdings(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    conds: list = [Holding.household_id == ctx.household_id]
    conds += _words(q, lambda p: [
        _like(Holding.name, p), _like(Holding.symbol, p), _like(Holding.deposit_ref, p), _like(Holding.notes, p),
    ])
    if q.amount is not None:
        low, high = amount_bounds(q.amount)
        conds.append(or_(
            _between(Holding.instalment, low, high),
            exists().where(HoldingTrade.holding_id == Holding.id, _between(HoldingTrade.amount, low, high)),
        ))
    stmt = select(Holding).where(*conds).order_by(
        Holding.start_date.desc().nulls_last(), Holding.created_at.desc(), Holding.id
    )
    rows, more = await _visible_rows(ctx, stmt, lambda r: holdings_api._visible(ctx, r))
    hits = [
        SearchHit(kind="holdings", id=r.id, title=r.name, subtitle=r.symbol or r.deposit_ref or "",
                  project_name=projects.get(r.project_id), date=r.start_date, amount=r.instalment, currency=r.currency)
        for (r,) in rows
    ]
    return SearchGroup(kind="holdings", hits=hits, more=more)


FINDERS = {
    "transactions": _transactions,
    "loans": _loans,
    "lendings": _lendings,
    "recurring": _recurring,
    "holdings": _holdings,
}


async def search_all(ctx: RequestContext, q: SearchQuery) -> SearchResponse:
    if q.is_empty:
        return SearchResponse(groups=[SearchGroup(kind=k, hits=[]) for k in KINDS])
    projects = dict(
        (await ctx.db.execute(select(Project.id, Project.name).where(Project.household_id == ctx.household_id))).all()
    )
    groups = []
    for kind in KINDS:
        finder = FINDERS.get(kind)
        groups.append(await finder(ctx, q, projects) if finder else SearchGroup(kind=kind, hits=[]))
    return SearchResponse(groups=groups)
