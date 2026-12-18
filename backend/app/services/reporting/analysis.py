"""Net worth over time, spending/income analysis, calendar (design 8.5, 8.6, 8.8)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models.enums import AccountType
from app.models.payee import Payee
from app.schemas.report import (
    AnalysisReport,
    CalendarDay,
    CalendarReport,
    DrillRef,
    MonthAmount,
    NetWorthPoint,
    NetWorthReport,
    NetWorthSeries,
)
from app.services.reporting.columns import month_end, net_worth_points, period_slices
from app.services.reporting.context import Col, ReportContext, clean
from app.services.reporting.query import ledger_rows
from app.services.reporting.statements import _ref, _total, _tree_lines, _type_drill, _account_drill
from app.services.reporting.table import Line, build_response
from app.services.reporting.values import ZERO, LedgerRow

BALANCE_TYPES = (AccountType.asset, AccountType.liability)


def _in_column(col: Col, row: LedgerRow) -> bool:
    return (col.project_id is None or row.project_id == col.project_id) and (
        col.txn_currency is None or row.currency == col.txn_currency
    )


def _balances_at(rc: ReportContext, rows: list[LedgerRow], col: Col, points: list[date]):
    """``{account: closing value}`` for every point, from one pass over date-sorted rows."""
    pending = sorted((r for r in rows if _in_column(col, r)), key=lambda r: r.date)
    held: dict[tuple, Decimal] = {}
    at = 0
    for point in points:
        while at < len(pending) and pending[at].date <= point:
            row = pending[at]
            target = rc.converter.target_for(row.currency, row.project_currency)
            key = (row.account_id, row.currency, target)
            held[key] = held.get(key, ZERO) + row.amount
            at += 1
        balances: dict[uuid.UUID, Decimal] = {}
        for (account_id, currency, target), amount in held.items():
            value = rc.converter.closing(amount, currency, target, point)
            balances[account_id] = balances.get(account_id, ZERO) + (value or ZERO)
        yield point, {a: clean(v) for a, v in balances.items()}


async def net_worth(rc: ReportContext) -> NetWorthReport:
    rows = await ledger_rows(
        rc.ctx.db, household_id=rc.ctx.household_id, view=rc.view, project_ids=rc.project_ids,
        date_to=rc.params.date_to, account_types=BALANCE_TYPES,
    )
    start = rc.params.date_from or min(rc.first_entry or rc.params.date_to, rc.params.date_to)
    start = min(start, rc.params.date_to)
    points = net_worth_points(start, rc.params.date_to)
    # the change table starts from the balance the day before, so the first day counts
    opening = start - timedelta(days=1)
    if rc.multi == "currency":
        bases = [Col(key=c, label=c, kind="currency", date_from=start, date_to=rc.params.date_to,
                     txn_currency=c, currency=c) for c in sorted({r.currency for r in rows})]
    elif rc.multi == "project":
        bases = [Col(key=str(p.id), label=p.name, kind="project", date_from=start,
                     date_to=rc.params.date_to, project_id=p.id, currency=p.base_currency)
                 for p in rc.projects]
    else:
        bases = []
        if rc.params.columns == "project":
            # one currency for everything: each project converted, then the combined total
            bases = [Col(key=str(p.id), label=p.name, kind="project", date_from=start,
                         date_to=rc.params.date_to, project_id=p.id, currency=rc.currency)
                     for p in rc.projects]
        bases.append(Col(key="total", label="Total", kind="total", date_from=start,
                         date_to=rc.params.date_to, currency=rc.currency))

    ids = {t: [a.id for a in rc.accounts_of(t)] for t in BALANCE_TYPES}
    series, first_last = [], []
    for col in bases:
        data, first, last = [], {}, {}
        for point, balances in _balances_at(rc, rows, col, [opening, *points]):
            if point == opening:
                first = balances
                continue
            assets = _total(balances, ids[AccountType.asset])
            liabilities = _total(balances, ids[AccountType.liability])
            data.append(NetWorthPoint(date=point, assets=assets, liabilities=liabilities,
                                      net_worth=clean(assets - liabilities)))
            last = balances
        series.append(NetWorthSeries(key=col.key, label=col.label, currency=col.currency, points=data))
        first_last.append((first, last))

    # start, end and change per base column; the table shows the top two levels of the chart
    def change_values(first: dict, last: dict) -> list[dict]:
        keys = set(first) | set(last)
        return [first, last, {k: clean(last.get(k, ZERO) - first.get(k, ZERO)) for k in keys}]

    per_col = [change_values(f, l) for f, l in first_last]
    subs = (("start", "Start"), ("end", "End"), ("change", "Change"))

    def at_sub(drill_factory):
        def drill(col: Col, sub: str | None) -> DrillRef | None:
            if sub == "change":
                return None
            as_of = opening if sub == "start" else col.date_to
            ref = drill_factory(Col(**{**col.__dict__, "date_to": as_of}), None)
            return ref

        return drill

    lines: list[Line] = []
    depth, rc.params.depth = rc.params.depth, min(rc.params.depth or 2, 2)
    totals = {}
    for account_type, label in ((AccountType.asset, "Total assets"),
                                (AccountType.liability, "Total liabilities")):
        section = account_type.value
        factory = _account_drill("closing", since=False)
        lines += _tree_lines(
            rc, rc.accounts_of(account_type), per_col, section,
            lambda account_id, inc, factory=factory: at_sub(factory(account_id, inc)),
        )
        values = [[_total(m, ids[account_type]) for m in col_maps] for col_maps in per_col]
        totals[account_type] = values
        lines.append(Line(key=f"total:{section}", label=label, kind="total", section=section,
                          values=values,
                          drill=at_sub(_type_drill(account_type, "closing", since=False))))
    rc.params.depth = depth
    worth = [
        [clean(a - l) for a, l in zip(assets, liabilities)]
        for assets, liabilities in zip(totals[AccountType.asset], totals[AccountType.liability])
    ]
    lines.append(Line(key="net_worth", label="Net worth", kind="computed", section="net_worth",
                      values=worth))
    lines.append(Line(
        key="net_worth_pct", label="Net worth change %", kind="computed", section="net_worth",
        values=[[None, None, (w[2] / abs(w[0]) * 100) if w[0] else None] for w in worth],
        is_percent=True,
    ))
    table = build_response(rc, "net-worth", bases, lines, subs=subs)
    return NetWorthReport(**table.model_dump(), series=series if rc.complete else [])


# --- spending and income analysis -----------------------------------------------------------------


async def analysis(rc: ReportContext, kind: AccountType, group_by: str) -> AnalysisReport:
    if group_by == "month":
        rc.params.compare = "none"  # each month would only ever fill one side
    rows = await ledger_rows(
        rc.ctx.db, household_id=rc.ctx.household_id, view=rc.view, project_ids=rc.project_ids,
        date_to=max([rc.params.date_to, *(c.date_to for c in rc.base_columns([]))]),
        account_types=[kind], by_payee=group_by == "payee",
    )
    cols = rc.base_columns(rows)
    accounts = rc.accounts_of(kind)
    lines: list[Line] = []

    def total_of(col: Col, subset=None) -> Decimal:
        chosen = rows if subset is None else subset
        return clean(sum(rc.movement(chosen, col).values(), ZERO))

    totals = [total_of(c) for c in cols]
    if group_by == "category":
        lines = _tree_lines(
            rc, accounts, [[rc.movement(rows, c)] for c in cols], kind.value,
            _account_drill("movement"),
        )
    else:
        names: dict[str, str] = {}
        groups: dict[str, list[LedgerRow]] = {}
        if group_by == "payee":
            payees = (
                await rc.ctx.db.execute(
                    select(Payee.id, Payee.name).where(Payee.household_id == rc.ctx.household_id)
                )
            ).all()
            known = {f"p:{pid}": name for pid, name in payees}
            for row in rows:
                key = row.payee_key or "none"
                groups.setdefault(key, []).append(row)
                names[key] = known.get(key) or (key[2:] if key.startswith("c:") else "No payee")
        elif group_by == "project":
            labels = {p.id: p.name for p in rc.projects}
            for row in rows:
                key = str(row.project_id)
                groups.setdefault(key, []).append(row)
                names[key] = labels[row.project_id]
        else:  # month
            for row in rows:
                if any(c.covers(row) for c in cols):
                    key = f"{row.date.year}-{row.date.month:02d}"
                    groups.setdefault(key, []).append(row)
                    names[key] = key

        def drill_for(key: str):
            def drill(col: Col, _sub) -> DrillRef:
                extra = {}
                if group_by == "payee":
                    extra["payee_key"] = key
                ref = _ref(col, account_type=kind.value, basis="movement", **extra)
                if group_by == "project":
                    ref = ref.model_copy(update={"project_id": uuid.UUID(key)})
                if group_by == "month":
                    year, month = (int(x) for x in key.split("-"))
                    first, last = date(year, month, 1), month_end(year, month)
                    ref = ref.model_copy(update={
                        "date_from": max(first, col.date_from or first),
                        "date_to": min(last, col.date_to),
                    })
                return ref

            return drill

        for key, subset in (groups.items() if cols else ()):
            values = [total_of(c, subset) for c in cols]
            if not any(values) and not rc.params.show_zero:
                continue
            lines.append(Line(key=f"{group_by}:{key}", label=names[key], kind="account",
                              section=kind.value, values=[[v] for v in values],
                              drill=drill_for(key)))
        if group_by == "month":
            lines.sort(key=lambda l: l.key)
        else:
            lines.sort(key=lambda l: (-l.values[0][0], l.label))

    share_at = next((i for i, c in enumerate(cols) if c.kind == "total"), 0)
    shares = {}
    if cols and totals[share_at]:
        shares = {l.key: l.values[share_at][0] / totals[share_at] * 100 for l in lines}
    if cols:
        lines.append(Line(key=f"total:{kind.value}", label="Total", kind="total", section="total",
                          values=[[v] for v in totals],
                          drill=_type_drill(kind, "movement")))

    monthly: list[MonthAmount] = []
    for col in cols:
        if col.kind not in ("total", "currency", "project"):
            continue
        first = col.date_from or rc.first_entry or col.date_to
        if first > col.date_to:
            continue
        for label, a, b in period_slices(first, col.date_to, "month", 1):
            window = Col(**{**col.__dict__, "date_from": a, "date_to": b})
            monthly.append(MonthAmount(month=label, column=col.key, amount=total_of(window)))

    table = build_response(rc, "analysis", cols, lines)
    return AnalysisReport(
        **table.model_dump(),
        shares=shares if rc.complete else {},
        monthly=monthly if rc.complete else [],
    )


# --- calendar -------------------------------------------------------------------------------------


async def calendar_report(rc: ReportContext) -> CalendarReport:
    start, end = rc.params.date_from, rc.params.date_to
    assert start is not None
    rows = await ledger_rows(
        rc.ctx.db, household_id=rc.ctx.household_id, view=rc.view, project_ids=rc.project_ids,
        date_from=start, date_to=end, account_types=[AccountType.income, AccountType.expense],
    )
    income_ids = {a.id for a in rc.accounts_of(AccountType.income)}
    by_day: dict[date, list[Decimal]] = {}
    for row in rows:
        slot = by_day.setdefault(row.date, [ZERO, ZERO])
        slot[0 if row.account_id in income_ids else 1] += rc.converter.movement(row) or ZERO
    days = [
        CalendarDay(date=d, income=clean(by_day.get(d, [ZERO, ZERO])[0]),
                    expense=clean(by_day.get(d, [ZERO, ZERO])[1]))
        for d in (date(start.year, start.month, n) for n in range(1, end.day + 1))
    ]
    return CalendarReport(**rc.meta("calendar"), days=days if rc.complete else [])
