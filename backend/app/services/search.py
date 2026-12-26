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
from app.models.account import Account
from app.models.enums import EntryDirection
from app.models.holding import Holding, HoldingTrade
from app.models.lending import Lending, LendingEntry
from app.models.loan import Loan
from app.models.payee import Payee
from app.models.project import Project
from app.models.recurring_entry import RecurringEntry
from app.models.todo import Todo, TodoFolder
from app.models.transaction import Transaction
from app.schemas.search import KINDS, SearchGroup, SearchHit, SearchResponse
from app.services.account_visibility import hidden_account_ids, hidden_payee_ids
from app.services.search_query import SearchQuery, amount_bounds
from app.services.todo_access import visible_folders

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


def _sees_loan_screens(ctx: RequestContext) -> bool:
    """The Loans and Investments screens need one of these; their records stay out of search without it."""
    return ctx.has_permission("transaction.create") or ctx.has_permission("report.view")


async def _loans(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    if not _sees_loan_screens(ctx):
        return SearchGroup(kind="loans", hits=[], more=False)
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
    if not _sees_loan_screens(ctx):
        return SearchGroup(kind="lendings", hits=[], more=False)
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
    if not _sees_loan_screens(ctx):
        return SearchGroup(kind="holdings", hits=[], more=False)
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


# --- kinds without an amount: matched on words only, and nothing at all for an amount-only query ---
async def _accounts(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    by_code = ctx.sees_all_projects  # codes are blanked for everyone else, so they can't be searched
    # codes are numbers: a number typed on its own is tried as an exact code, by people who see codes
    code_typed = q.amount_text if by_code and not q.words else None
    if not q.words and not code_typed:
        return SearchGroup(kind="accounts", hits=[])
    hidden = await hidden_account_ids(ctx)  # private account names, as on the Accounts screen
    conds: list = [Account.household_id == ctx.household_id, Account.is_active.is_(True)]
    conds += _words(q, lambda p: [_like(Account.name, p), *([_like(Account.code, p)] if by_code else [])])
    if code_typed:  # exactly that code, so "500" doesn't list 5000 and 5500
        conds.append(Account.code == code_typed)
    stmt = select(Account).where(*conds).order_by(Account.name, Account.code, Account.id)
    rows, more = await _visible_rows(ctx, stmt, lambda a: a.id not in hidden)
    hits = [
        SearchHit(kind="accounts", id=a.id, title=a.name, subtitle=ctx.shown_code(a.code), currency=a.currency)
        for (a,) in rows
    ]
    return SearchGroup(kind="accounts", hits=hits, more=more)


async def _payees(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    if not q.words:
        return SearchGroup(kind="payees", hits=[])
    hidden = await hidden_payee_ids(ctx)  # names used only in projects the caller can't open
    conds: list = [Payee.household_id == ctx.household_id, *_words(q, lambda p: [_like(Payee.name, p)])]
    stmt = select(Payee).where(*conds).order_by(Payee.name, Payee.id)
    rows, more = await _visible_rows(ctx, stmt, lambda p: p.id not in hidden)
    return SearchGroup(kind="payees", hits=[SearchHit(kind="payees", id=p.id, title=p.name) for (p,) in rows], more=more)


async def _todos(ctx: RequestContext, q: SearchQuery, projects: dict) -> SearchGroup:
    if not q.words or ctx.nominee:  # nominees have no to-dos screen
        return SearchGroup(kind="todos", hits=[])
    folders, _live = await visible_folders(ctx)  # Only-me folders for their maker alone
    by_id = {f.id: f for f in folders}
    if not by_id:
        return SearchGroup(kind="todos", hits=[])
    conds: list = [Todo.household_id == ctx.household_id, Todo.folder_id.in_(list(by_id))]
    conds += _words(q, lambda p: [_like(Todo.title, p), _like(Todo.notes, p), _like(TodoFolder.name, p)])
    stmt = (
        select(Todo).join(TodoFolder, TodoFolder.id == Todo.folder_id).where(*conds)
        .order_by(Todo.created_at.desc(), Todo.id)
    )
    rows, more = await _visible_rows(ctx, stmt, lambda t: t.folder_id in by_id)
    hits = [
        SearchHit(kind="todos", id=t.id, title=t.title, subtitle=by_id[t.folder_id].name,
                  project_name=projects.get(by_id[t.folder_id].project_id), date=t.due_on,
                  status="done" if t.done_at else None, folder_id=t.folder_id)
        for (t,) in rows
    ]
    return SearchGroup(kind="todos", hits=hits, more=more)


FINDERS = {
    "transactions": _transactions,
    "loans": _loans,
    "lendings": _lendings,
    "recurring": _recurring,
    "holdings": _holdings,
    "accounts": _accounts,
    "payees": _payees,
    "todos": _todos,
}


async def search_all(ctx: RequestContext, q: SearchQuery) -> SearchResponse:
    low, high = amount_bounds(q.amount) if q.amount is not None else (None, None)
    read = {"words": q.words, "amount_min": low, "amount_max": high}
    if q.is_empty:
        return SearchResponse(groups=[SearchGroup(kind=k, hits=[]) for k in KINDS], **read)
    projects = dict(
        (await ctx.db.execute(select(Project.id, Project.name).where(Project.household_id == ctx.household_id))).all()
    )
    groups = []
    for kind in KINDS:
        finder = FINDERS.get(kind)
        groups.append(await finder(ctx, q, projects) if finder else SearchGroup(kind=kind, hits=[]))
    return SearchResponse(groups=groups, **read)
