"""What one report request sees: access, amounts, currency view and columns."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select

from app.api.deps import RequestContext
from app.models.account import Account
from app.models.enums import AccountType
from app.models.project import Project
from app.models.transaction import Transaction
from app.schemas.report import MissingRate, ReportColumn
from app.services.account_visibility import hidden_account_ids
from app.services.balances import BalanceView
from app.services.currencies import assert_known_currency, household_settings, NO_ORG_CURRENCY
from app.services.rates import load_rate_book
from app.services.reporting.columns import period_slices, previous_period, same_period_last_year
from app.services.reporting.query import ledger_rows, posted_conditions
from app.services.reporting.values import ZERO, Converter, LedgerRow, Part

MAX_COLUMNS = 24
#: residue of dividing by an inverse rate; anything smaller is zero
EPSILON = Decimal("0.000001")


def clean(value: Decimal) -> Decimal:
    return ZERO if abs(value) < EPSILON else value


@dataclass
class ReportParams:
    date_to: date
    date_from: date | None = None
    project_ids: list[uuid.UUID] | None = None
    currency_view: str = "mine"
    currency: str | None = None
    compare: str = "none"
    columns: str = "total"
    depth: int | None = None
    show_zero: bool = False


@dataclass(frozen=True)
class Col:
    """One set of figures: a date range, optionally one project or one transaction currency."""

    key: str
    label: str
    kind: str
    date_to: date
    date_from: date | None = None
    project_id: uuid.UUID | None = None
    txn_currency: str | None = None
    currency: str | None = None

    def covers(self, row: LedgerRow, *, since: bool = True) -> bool:
        if self.project_id is not None and row.project_id != self.project_id:
            return False
        if self.txn_currency is not None and row.currency != self.txn_currency:
            return False
        if row.date > self.date_to:
            return False
        return not since or self.date_from is None or row.date >= self.date_from

    def public(self, sub: str | None = None, label: str | None = None) -> ReportColumn:
        return ReportColumn(
            key=self.key if sub is None else f"{self.key}:{sub}",
            label=self.label if label is None else label,
            kind=self.kind if sub is None else sub,
            currency=self.currency,
            date_from=self.date_from,
            date_to=self.date_to,
            project_id=self.project_id,
        )


@dataclass
class ReportContext:
    ctx: RequestContext
    params: ReportParams
    view: BalanceView
    restricted: bool
    #: included projects, in display order
    projects: list[Project]
    accounts: list[Account]
    converter: Converter
    currency: str | None
    fiscal_start: int
    org_name: str
    first_entry: date | None = field(default=None)
    #: which part of each amount the figures show
    part: Part = "total"
    _raw_rows: dict[tuple, list[LedgerRow]] = field(default_factory=dict, repr=False)

    async def rows(self, **kwargs) -> list[LedgerRow]:
        """Ledger rows for the report, read once per distinct set of arguments and shown as
        ``self.part``. Every row is kept, so each part sees the same columns."""
        kwargs.setdefault("household_id", self.ctx.household_id)
        kwargs.setdefault("view", self.view)
        kwargs.setdefault("project_ids", self.project_ids)
        kwargs.setdefault("date_to", self.params.date_to)

        def freeze(value):
            if isinstance(value, (set, frozenset, list, tuple)):
                return tuple(sorted(value, key=str))
            return value

        key = tuple(sorted(((k, freeze(v)) for k, v in kwargs.items()), key=lambda kv: kv[0]))
        if key not in self._raw_rows:
            self._raw_rows[key] = await ledger_rows(self.ctx.db, **kwargs)
        return [r.only(self.part) for r in self._raw_rows[key]]

    # --- facts -----------------------------------------------------------------------------------
    @property
    def project_ids(self) -> list[uuid.UUID]:
        return [p.id for p in self.projects]

    @property
    def multi(self) -> str | None:
        """``"currency"``/``"project"`` when the view has no single total, else ``None``."""
        if self.params.currency_view == "entered":
            return "currency"
        if self.params.currency_view == "project" and len(
            {p.base_currency for p in self.projects}
        ) > 1:
            return "project"
        return None

    def accounts_of(self, *types: AccountType) -> list[Account]:
        return [a for a in self.accounts if a.type in types]

    def cash_ids(self) -> set[uuid.UUID]:
        """Asset accounts flagged cash-or-bank, and everything under them. A flagged liability
        (a card or overdraft) is a payment account for permissions, not cash."""
        children: dict[uuid.UUID, list[uuid.UUID]] = {}
        for a in self.accounts:
            if a.parent_account_id is not None:
                children.setdefault(a.parent_account_id, []).append(a.id)
        out: set[uuid.UUID] = set()
        stack = [a.id for a in self.accounts if a.is_cash and a.type is AccountType.asset]
        while stack:
            current = stack.pop()
            if current not in out:
                out.add(current)
                stack.extend(children.get(current, []))
        return out

    # --- columns ---------------------------------------------------------------------------------
    def base_columns(
        self, rows: Sequence[LedgerRow], *, allow_compare: bool = True, all_history: bool = False
    ) -> list[Col]:
        """The report's value columns, before sub-columns and change columns.

        ``all_history``: the report shows balances, so a currency used only before the period
        still gets its column.
        """
        p = self.params
        start, end = p.date_from, p.date_to
        if self.multi == "currency":
            since = None if all_history else start
            used = sorted(
                {r.currency for r in rows if r.date <= end and (since is None or r.date >= since)}
            )
            return [
                Col(key=c, label=c, kind="currency", date_from=start, date_to=end,
                    txn_currency=c, currency=c)
                for c in used
            ]
        if self.multi == "project":
            return [
                Col(key=str(pr.id), label=pr.name, kind="project", date_from=start, date_to=end,
                    project_id=pr.id, currency=pr.base_currency)
                for pr in self.projects
            ]
        total = Col(key="total", label="Total", kind="total", date_from=start, date_to=end,
                    currency=self.currency)
        if p.columns == "total":
            if p.compare == "none" or not allow_compare or start is None:
                return [total]
            shift = previous_period if p.compare == "previous" else same_period_last_year
            cmp_from, cmp_to = shift(start, end)
            return [
                total,
                Col(key="compare", label="Previous period" if p.compare == "previous" else "Last year",
                    kind="compare", date_from=cmp_from, date_to=cmp_to, currency=self.currency),
            ]
        if p.columns == "project":
            cols = [
                Col(key=str(pr.id), label=pr.name, kind="project", date_from=start, date_to=end,
                    project_id=pr.id, currency=self.currency)
                for pr in self.projects
            ]
        else:
            first = start or self.first_entry or end
            cols = [
                Col(key=f"{p.columns}:{a.isoformat()}", label=label, kind="period", date_from=a,
                    date_to=b, currency=self.currency)
                for label, a, b in period_slices(first, end, p.columns, self.fiscal_start)
            ]
        if len(cols) > MAX_COLUMNS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"more than {MAX_COLUMNS} columns; narrow the period",
            )
        return [*cols, total]

    # --- values ----------------------------------------------------------------------------------
    def target_of(self, col: Col) -> str:
        assert col.currency is not None
        return col.currency

    def movement(
        self, rows: Iterable[LedgerRow], col: Col, *, since: bool = True
    ) -> dict[uuid.UUID, Decimal]:
        """Movement value per account over the column (``since=False``: all history to its end)."""
        out: dict[uuid.UUID, Decimal] = {}
        for row in rows:
            if col.covers(row, since=since):
                value = self.converter.movement(row)
                out[row.account_id] = out.get(row.account_id, ZERO) + (value or ZERO)
        return {a: clean(v) for a, v in out.items()}

    def closing(self, rows: Iterable[LedgerRow], col: Col) -> dict[uuid.UUID, Decimal]:
        """Closing value per account as of the column's end date."""
        held: dict[tuple[uuid.UUID, str, str], Decimal] = {}
        for row in rows:
            if col.covers(row, since=False):
                target = self.converter.target_for(row.currency, row.project_currency)
                key = (row.account_id, row.currency, target)
                held[key] = held.get(key, ZERO) + row.amount
        out: dict[uuid.UUID, Decimal] = {}
        for (account_id, currency, target), amount in held.items():
            value = self.converter.closing(amount, currency, target, col.date_to)
            out[account_id] = out.get(account_id, ZERO) + (value or ZERO)
        return {a: clean(v) for a, v in out.items()}

    # --- outcome ---------------------------------------------------------------------------------
    @property
    def complete(self) -> bool:
        return not self.converter.missing

    def missing(self) -> list[MissingRate]:
        return [
            MissingRate(from_currency=a, to_currency=b, on_date=on)
            for (a, b), on in sorted(self.converter.missing.items())
        ]

    def meta(self, report: str) -> dict:
        return {
            "report": report,
            "currency": self.currency,
            "currency_view": self.params.currency_view,
            "restricted": self.restricted,
            "complete": self.complete,
            "missing_rates": self.missing(),
        }


async def build_context(
    ctx: RequestContext, params: ReportParams, *, balances_report: str | None = None
) -> ReportContext:
    """``balances_report``: the report's name when it shows balances, which needs all projects."""
    if balances_report is not None and ctx.accessible_project_ids() is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"{balances_report} requires access to all projects",
        )
    view = await ctx.balance_view()

    stmt = select(Project).where(Project.household_id == ctx.household_id)
    if view.project_ids is not None:
        stmt = stmt.where(Project.id.in_(view.project_ids))
    if params.project_ids:
        # a project the caller cannot access drops out; it never widens the report
        stmt = stmt.where(Project.id.in_(params.project_ids))
    projects = list(
        (await ctx.db.execute(stmt.order_by(Project.sort_order, Project.created_at, Project.id)))
        .scalars()
        .all()
    )

    full = view.full_amount_project_ids
    restricted = full is not None and any(p.id not in full for p in projects)

    hidden = await hidden_account_ids(ctx)  # no entry in this report uses them
    accounts = [
        a
        for a in (
            await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id))
        ).scalars()
        if a.id not in hidden
    ]
    settings = await household_settings(ctx.db, ctx.household_id)
    book = await load_rate_book(ctx.db, ctx.household_id)

    target: str | None = None
    mode = "convert"
    if params.currency_view == "entered":
        mode = "entered"
    elif params.currency_view == "project":
        mode = "project"
        shared = {p.base_currency for p in projects}
        target = shared.pop() if len(shared) == 1 else None
    elif params.currency_view == "other":
        if not params.currency:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="currency is required"
            )
        target = await assert_known_currency(ctx.db, params.currency)
    else:
        target = (ctx.member.report_currency if ctx.member else None) or settings.base_currency
        if target is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NO_ORG_CURRENCY)

    first_entry = (
        await ctx.db.execute(
            select(func.min(Transaction.date)).where(
                *posted_conditions(ctx.household_id, view),
                Transaction.project_id.in_([p.id for p in projects]),
            )
        )
    ).scalar_one_or_none()

    return ReportContext(
        ctx=ctx,
        params=params,
        view=view,
        restricted=restricted,
        projects=projects,
        accounts=accounts,
        converter=Converter(book=book, target=target if mode == "convert" else None, mode=mode),
        currency=target,
        fiscal_start=settings.fiscal_year_start_month or 1,
        org_name=settings.name,
        first_entry=first_entry,
    )
