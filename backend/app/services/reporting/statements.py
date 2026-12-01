"""Trial balance, income and expenses, balance sheet, cash flow statement (design 8.1-8.4)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from datetime import timedelta
from decimal import Decimal

from app.models.enums import AccountType
from app.schemas.report import DrillRef, ReportResponse
from app.services.reporting.columns import fiscal_year_start
from app.services.reporting.context import Col, ReportContext, clean
from app.services.reporting.query import ledger_rows
from app.services.reporting.table import Line, build_response
from app.services.reporting.tree import build_tree
from app.services.reporting.values import ZERO

TOLERANCE = Decimal("0.01")
DEBIT_TYPES = (AccountType.asset, AccountType.expense)
Amounts = Mapping[uuid.UUID, Decimal]


async def _rows(rc: ReportContext, **kwargs):
    return await ledger_rows(
        rc.ctx.db,
        household_id=rc.ctx.household_id,
        view=rc.view,
        project_ids=rc.project_ids,
        date_to=kwargs.pop("date_to", rc.params.date_to),
        **kwargs,
    )


def _ref(col: Col, **kwargs) -> DrillRef:
    kwargs.setdefault("date_from", col.date_from)
    kwargs.setdefault("date_to", col.date_to)
    return DrillRef(project_id=col.project_id, txn_currency=col.txn_currency, **kwargs)


def _total(amounts: Amounts, ids) -> Decimal:
    return clean(sum((amounts.get(i, ZERO) for i in ids), ZERO))


def _tree_lines(
    rc: ReportContext,
    accounts,
    per_col: Sequence[Sequence[Amounts]],
    section: str,
    drill_for,
) -> list[Line]:
    """``per_col[c][s]`` maps account id to its directly posted figure."""
    n_cols = len(per_col)
    n_subs = len(per_col[0]) if per_col else 1
    own = {
        a.id: [per_col[c][s].get(a.id, ZERO) for c in range(n_cols) for s in range(n_subs)]
        for a in accounts
    }
    lines = []
    for row in build_tree(
        accounts, own, columns=n_cols * n_subs, depth=rc.params.depth,
        show_zero=rc.params.show_zero,
    ):
        values = [row.values[c * n_subs:(c + 1) * n_subs] for c in range(n_cols)]
        lines.append(
            Line(
                key=f"{section}:{row.key}",
                label=row.label,
                kind=row.kind,
                section=section,
                depth=row.depth,
                account_id=row.account_id,
                has_children=row.has_children,
                values=values,
                drill=drill_for(row.account_id, row.kind == "account"),
            )
        )
    return lines


def _account_drill(basis: str, *, since: bool = True, cash: bool = False):
    def for_account(account_id, include_descendants):
        def drill(col: Col, sub: str | None) -> DrillRef:
            extra = {} if since else {"date_from": None}
            return _ref(
                col, account_id=account_id, include_descendants=include_descendants,
                basis=basis, cash_only=cash, side=sub if sub in ("in", "out") else None, **extra,
            )

        return drill

    return for_account


def _type_drill(account_type: AccountType, basis: str, *, since: bool = True, cash: bool = False):
    def drill(col: Col, sub: str | None) -> DrillRef:
        extra = {} if since else {"date_from": None}
        return _ref(
            col, account_type=account_type.value, basis=basis, cash_only=cash,
            side=sub if sub in ("in", "out") else None, **extra,
        )

    return drill


def _simple(key: str, label: str, section: str, values, *, kind="total", drill=None, percent=False):
    return Line(
        key=key, label=label, kind=kind, section=section, values=[[v] for v in values],
        drill=drill, is_percent=percent,
    )


# --- trial balance --------------------------------------------------------------------------------


async def trial_balance(rc: ReportContext) -> ReportResponse:
    rows = await _rows(rc)
    cols = rc.base_columns(rows, allow_compare=False, all_history=True)
    by_id = {a.id: a for a in rc.accounts}

    def level(account) -> int:
        depth, seen = 1, {account.id}
        while account.parent_account_id in by_id and account.parent_account_id not in seen:
            account = by_id[account.parent_account_id]
            seen.add(account.id)
            depth += 1
        return depth

    def collapsed(account_id: uuid.UUID) -> uuid.UUID:
        account = by_id[account_id]
        while rc.params.depth is not None and level(account) > rc.params.depth:
            account = by_id[account.parent_account_id]
        return account.id

    per_col = []
    for col in cols:
        amounts: dict[uuid.UUID, Decimal] = {}
        for account_id, value in rc.movement(rows, col, since=False).items():
            key = collapsed(account_id)
            amounts[key] = amounts.get(key, ZERO) + value
        per_col.append(amounts)

    def split(account, value: Decimal) -> list[Decimal]:
        debit_side = (account.type in DEBIT_TYPES) == (value >= 0)
        return [abs(value), ZERO] if debit_side else [ZERO, abs(value)]

    lines: list[Line] = []
    totals = [[ZERO, ZERO] for _ in cols]
    for account in sorted(rc.accounts, key=lambda a: a.code):
        figures = [clean(m.get(account.id, ZERO)) for m in per_col]
        if not any(figures) and not (rc.params.show_zero and account.is_active):
            continue
        values = [split(account, v) for v in figures]
        for i, (debit, credit) in enumerate(values):
            totals[i][0] += debit
            totals[i][1] += credit
        # a row stands for its whole subtree only when depth collapsed it
        collapsed_here = rc.params.depth is not None and level(account) == rc.params.depth
        lines.append(
            Line(
                key=f"account:{account.id}", label=f"{account.code} {account.name}", kind="account",
                section="accounts", account_id=account.id, values=values,
                drill=_account_drill("movement", since=False)(account.id, collapsed_here),
            )
        )
    lines.append(Line(key="total", label="Total", kind="total", section="total", values=totals))

    balanced = None
    if not rc.restricted:
        balanced = all(abs(d - c) <= TOLERANCE for d, c in totals)
    return build_response(
        rc, "trial-balance", cols, lines,
        subs=(("debit", "Debit"), ("credit", "Credit")), balanced=balanced,
    )


# --- income and expenses --------------------------------------------------------------------------

PL_SECTIONS = ((AccountType.income, "income", "Total income"),
               (AccountType.expense, "expense", "Total expenses"))


async def profit_loss(rc: ReportContext) -> ReportResponse:
    probe = rc.base_columns([])
    since = None if rc.multi or any(c.date_from is None for c in probe) else min(c.date_from for c in probe)
    until = max([rc.params.date_to, *(c.date_to for c in probe)])
    rows = await _rows(
        rc, date_from=since, date_to=until,
        account_types=[AccountType.income, AccountType.expense],
    )
    cols = rc.base_columns(rows)
    movements = [rc.movement(rows, col) for col in cols]

    lines: list[Line] = []
    section_totals = {}
    for account_type, section, total_label in PL_SECTIONS:
        accounts = rc.accounts_of(account_type)
        lines += _tree_lines(
            rc, accounts, [[m] for m in movements], section, _account_drill("movement")
        )
        totals = [_total(m, [a.id for a in accounts]) for m in movements]
        section_totals[section] = totals
        lines.append(
            _simple(f"total:{section}", total_label, section, totals,
                    drill=_type_drill(account_type, "movement"))
        )
    income, expense = section_totals["income"], section_totals["expense"]
    net = [clean(i - e) for i, e in zip(income, expense)]
    lines.append(_simple("net", "Net", "net", net, kind="computed"))
    lines.append(
        _simple("savings_rate", "Savings rate %", "net",
                [n / i * 100 if i > 0 else None for n, i in zip(net, income)],
                kind="computed", percent=True)
    )
    return build_response(rc, "profit-loss", cols, lines)


# --- balance sheet --------------------------------------------------------------------------------


async def balance_sheet(rc: ReportContext) -> ReportResponse:
    probe = rc.base_columns([])
    until = max([rc.params.date_to, *(c.date_to for c in probe)])
    rows = await _rows(rc, date_to=until)
    cols = rc.base_columns(rows, all_history=True)
    closing = [rc.closing(rows, col) for col in cols]
    movement = [rc.movement(rows, col, since=False) for col in cols]

    ids = {t: [a.id for a in rc.accounts_of(t)] for t in AccountType}
    lines: list[Line] = []
    net_at_closing = {}
    for account_type, section, total_label in (
        (AccountType.asset, "asset", "Total assets"),
        (AccountType.liability, "liability", "Total liabilities"),
    ):
        lines += _tree_lines(
            rc, rc.accounts_of(account_type), [[m] for m in closing], section,
            _account_drill("closing", since=False),
        )
        totals = [_total(m, ids[account_type]) for m in closing]
        net_at_closing[section] = totals
        lines.append(
            _simple(f"total:{section}", total_label, section, totals,
                    drill=_type_drill(account_type, "closing", since=False))
        )
    net_worth = [clean(a - b) for a, b in zip(net_at_closing["asset"], net_at_closing["liability"])]
    lines.append(_simple("net_worth", "Net worth", "net_worth", net_worth, kind="computed"))

    lines += _tree_lines(
        rc, rc.accounts_of(AccountType.equity), [[m] for m in movement], "equity",
        _account_drill("movement", since=False),
    )
    equity = [_total(m, ids[AccountType.equity]) for m in movement]

    earlier, current, year_starts = [], [], []
    for col in cols:
        start = fiscal_year_start(col.date_to, rc.fiscal_start)
        year_starts.append(start)
        before = Col(**{**col.__dict__, "date_from": None, "date_to": start - timedelta(days=1)})
        this_year = Col(**{**col.__dict__, "date_from": start})
        for bucket, window in ((earlier, before), (current, this_year)):
            m = rc.movement(rows, window)
            bucket.append(clean(_total(m, ids[AccountType.income]) - _total(m, ids[AccountType.expense])))

    def surplus_drill(this_year: bool):
        def drill(col: Col, _sub) -> DrillRef:
            start = fiscal_year_start(col.date_to, rc.fiscal_start)
            if this_year:
                return _ref(col, basis="surplus", date_from=start)
            return _ref(col, basis="surplus", date_from=None, date_to=start - timedelta(days=1))

        return drill

    lines.append(_simple("surplus:earlier", "Surplus from earlier years", "equity", earlier,
                         kind="surplus", drill=surplus_drill(False)))
    lines.append(_simple("surplus:current", "Surplus this financial year", "equity", current,
                         kind="surplus", drill=surplus_drill(True)))

    at_movement = [
        _total(m, ids[AccountType.asset]) - _total(m, ids[AccountType.liability]) for m in movement
    ]
    fx = [clean(n - m) for n, m in zip(net_worth, at_movement)]
    if any(fx):
        lines.append(
            _simple("fx_difference", "Exchange difference", "equity", fx, kind="fx_diff",
                    drill=lambda col, _s: _ref(col, basis="fx_diff", date_from=None))
        )
    total_equity = [clean(sum(parts, ZERO)) for parts in zip(equity, earlier, current, fx)]
    lines.append(_simple("total:equity", "Total equity", "equity", total_equity, kind="computed"))

    balanced = None
    if not rc.restricted:
        balanced = all(abs(e - n) <= TOLERANCE for e, n in zip(total_equity, net_worth))
    return build_response(rc, "balance-sheet", cols, lines, balanced=balanced)


# --- cash flow statement --------------------------------------------------------------------------

CASH_GROUPS = (
    (AccountType.income, "income", "Income received"),
    (AccountType.expense, "expense", "Spending paid"),
    (AccountType.asset, "asset", "Investments and assets"),
    (AccountType.liability, "liability", "Loans and cards"),
    (AccountType.equity, "equity", "Owner and opening"),
)


async def cash_flow_statement(rc: ReportContext) -> ReportResponse:
    cash = rc.cash_ids()
    all_rows = await _rows(rc, date_to=max([rc.params.date_to, *(c.date_to for c in rc.base_columns([]))]))
    held = [r for r in all_rows if r.account_id in cash]
    others = await _rows(
        rc, cash_account_ids=cash,
        date_to=max([rc.params.date_to, *(c.date_to for c in rc.base_columns([]))]),
    ) if cash else []
    cols = rc.base_columns(all_rows, all_history=True)
    # cash in, out and net side by side only when there is a single period to show
    detailed = len(cols) == 1
    subs = (("in", "Cash in"), ("out", "Cash out"), ("net", "Net")) if detailed else ((None, None),)
    by_id = {a.id: a for a in rc.accounts}

    per_col: list[list[dict]] = []
    for col in cols:
        cash_in: dict[uuid.UUID, Decimal] = {}
        cash_out: dict[uuid.UUID, Decimal] = {}
        for row in others:
            if not col.covers(row):
                continue
            value = rc.converter.movement(row)
            if value is None:
                continue
            # positive = the type's natural side; a debit takes cash, a credit brings it
            effect = -value if by_id[row.account_id].type in DEBIT_TYPES else value
            bucket = cash_in if effect > 0 else cash_out
            bucket[row.account_id] = bucket.get(row.account_id, ZERO) + abs(effect)
        ids = set(cash_in) | set(cash_out)
        net = {i: clean(cash_in.get(i, ZERO) - cash_out.get(i, ZERO)) for i in ids}
        per_col.append([cash_in, cash_out, net] if detailed else [net])

    n_subs = len(subs)
    lines: list[Line] = []
    group_totals = []
    for account_type, section, label in CASH_GROUPS:
        accounts = [a for a in rc.accounts_of(account_type) if a.id not in cash]
        tree = _tree_lines(rc, accounts, per_col, section, _account_drill("movement", cash=True))
        totals = [
            [_total(per_col[c][s], [a.id for a in accounts]) for s in range(n_subs)]
            for c in range(len(cols))
        ]
        lines += tree
        group_totals.append(totals)
        lines.append(
            Line(key=f"total:{section}", label=label, kind="total", section=section, values=totals,
                 drill=_type_drill(account_type, "movement", cash=True))
        )

    net_movement = [
        [clean(sum((g[c][s] for g in group_totals), ZERO)) for s in range(n_subs)]
        for c in range(len(cols))
    ]
    lines.append(Line(key="net_movement", label="Net cash movement", kind="computed",
                      section="cash", values=net_movement))

    opening, closing = [], []
    for col in cols:
        if col.date_from is None:
            opening.append(ZERO)
        else:
            before = Col(**{**col.__dict__, "date_from": None,
                            "date_to": col.date_from - timedelta(days=1)})
            opening.append(_total(rc.closing(held, before), cash))
        closing.append(_total(rc.closing(held, col), cash))
    difference = [
        clean(c - o - n[-1]) for c, o, n in zip(closing, opening, net_movement)
    ]

    def padded(values):  # balances sit in the Net column
        return [[None] * (n_subs - 1) + [v] for v in values]

    lines.append(Line(key="cash_opening", label="Opening cash", kind="computed", section="cash",
                      values=padded(opening)))
    if any(difference):
        lines.append(Line(key="fx_difference", label="Exchange difference on cash", kind="computed",
                          section="cash", values=padded(difference)))
    lines.append(Line(key="cash_closing", label="Closing cash", kind="computed", section="cash",
                      values=padded(closing)))
    return build_response(rc, "cash-flow-statement", cols, lines, subs=subs)
