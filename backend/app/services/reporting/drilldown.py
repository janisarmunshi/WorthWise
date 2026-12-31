"""The entries behind a report figure, and the exchange-difference breakdown (design 10.1)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select

from app.models.account import Account
from app.models.currency import Currency
from app.models.enums import AccountType, EntryDirection
from app.models.payee import Payee
from app.models.transaction import Transaction, TransactionLine
from app.schemas.report import (
    CurrencySubtotal,
    EntriesReport,
    EntryRow,
    FxDifferenceReport,
    FxDifferenceRow,
)
from app.services.hidden_amounts import hidden_for_lines
from app.services.ledger_view import descendant_ids
from app.services.reporting.context import Col, ReportContext, clean
from app.services.reporting.parts import _round
from app.services.reporting.query import has_line_on, ledger_rows, posted_conditions
from app.services.reporting.values import ZERO, LedgerRow

DEBIT_TYPES = (AccountType.asset, AccountType.expense)


@dataclass
class EntryFilter:
    account_id: uuid.UUID | None = None
    include_descendants: bool = True
    account_type: str | None = None
    basis: str = "movement"
    cash_only: bool = False
    side: str | None = None
    payee_key: str | None = None
    project_id: uuid.UUID | None = None
    txn_currency: str | None = None
    limit: int = 100
    offset: int = 0


def _name_currency(rc: ReportContext, f: EntryFilter) -> None:
    """A figure from one column of a multi-column view has that column's currency."""
    if rc.currency is not None:
        return
    if rc.converter.mode == "entered":
        rc.currency = f.txn_currency
    elif f.project_id is not None:
        rc.currency = next(
            (p.base_currency for p in rc.projects if p.id == f.project_id), None
        )


def _account_ids(rc: ReportContext, f: EntryFilter) -> set[uuid.UUID]:
    if f.account_id is not None:
        ids = (
            descendant_ids(rc.accounts, f.account_id) if f.include_descendants else {f.account_id}
        )
    elif f.account_type is not None:
        ids = {a.id for a in rc.accounts_of(AccountType(f.account_type))}
    else:
        ids = {a.id for a in rc.accounts}
    return ids - rc.cash_ids() if f.cash_only else ids


def _payee_condition(key: str):
    kind, _, rest = key.partition(":")
    invalid = HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="invalid payee_key"
    )
    if kind == "p":
        try:
            return Transaction.payee_id == uuid.UUID(rest)
        except ValueError:
            raise invalid from None
    if kind not in ("c", "none"):
        raise invalid
    blank = func.coalesce(func.trim(Transaction.counterparty), "")
    return (Transaction.payee_id.is_(None)) & (blank == (rest if kind == "c" else ""))


async def entries(rc: ReportContext, f: EntryFilter) -> EntriesReport:
    _name_currency(rc, f)
    ids = _account_ids(rc, f)
    types = {a.id: a.type for a in rc.accounts}
    names = {a.id: a.name for a in rc.accounts}
    projects = {p.id: p for p in rc.projects}
    end, start = rc.params.date_to, rc.params.date_from

    conditions = posted_conditions(rc.ctx.household_id, rc.view)
    conditions += [
        Transaction.project_id.in_(rc.project_ids),
        TransactionLine.account_id.in_(ids),
        Transaction.date <= end,
    ]
    if f.basis != "closing" and start is not None:
        conditions.append(Transaction.date >= start)
    if f.project_id is not None:
        conditions.append(Transaction.project_id == f.project_id)
    if f.txn_currency is not None:
        conditions.append(Transaction.currency == f.txn_currency)
    if f.cash_only:
        conditions.append(has_line_on(rc.cash_ids()))
    if f.side is not None:  # money in is a credit on the other account, money out a debit
        wanted = EntryDirection.credit if f.side == "in" else EntryDirection.debit
        conditions.append(TransactionLine.direction == wanted)
    if f.payee_key is not None:
        conditions.append(_payee_condition(f.payee_key))

    stmt = (
        select(
            Transaction.id, Transaction.date, Transaction.project_id, Transaction.description,
            func.coalesce(Payee.name, Transaction.counterparty), TransactionLine.account_id,
            Transaction.currency, Transaction.project_rate, TransactionLine.direction,
            TransactionLine.primary_amount, TransactionLine.id,
            TransactionLine.hidden_enc.is_not(None),
        )
        .select_from(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .outerjoin(Payee, Payee.id == Transaction.payee_id)
        .where(*conditions)
        .order_by(
            Transaction.date, Transaction.created_at, Transaction.id,
            TransactionLine.sort_order, TransactionLine.id,
        )
    )

    lines = (await rc.ctx.db.execute(stmt)).all()
    hidden = await hidden_for_lines(
        rc.ctx.db, [r[10] for r in lines if r[11]], view=rc.view
    )
    places = dict((await rc.ctx.db.execute(select(Currency.code, Currency.decimals))).all())

    def two(p: Decimal, s: Decimal, code: str) -> tuple[Decimal, Decimal, Decimal]:
        """Each part to the currency's places; Total is the sum of the two."""
        p, s = _round(p, places.get(code, 2)), _round(s, places.get(code, 2))
        return p, s, p + s

    found = []
    sub_p: dict[str, Decimal] = {}
    sub_s: dict[str, Decimal] = {}
    tot_p = tot_s = ZERO
    for (txn_id, day, project_id, description, payee, account_id, currency, rate, direction,
         primary, line_id, _) in lines:
        # a viewer without secondary access gets nothing in ``hidden``, so secondary is 0
        parts = {"primary": primary, "secondary": hidden.get(line_id, ZERO)}
        debit = direction is EntryDirection.debit
        debit_type = types[account_id] in DEBIT_TYPES
        project_currency = projects[project_id].base_currency
        target = rc.converter.target_for(currency, project_currency)
        values: dict[str, Decimal] = {}
        converted: dict[str, Decimal | None] = {}
        for name, line_amount in parts.items():
            value = line_amount if debit == debit_type else -line_amount
            if f.cash_only:  # shown as the effect on cash
                value = -line_amount if debit else line_amount
                if f.side is not None:
                    value = line_amount
            values[name] = value
            if f.basis == "closing":
                converted[name] = rc.converter.closing(value, currency, target, end)
            else:
                converted[name] = rc.converter.movement(
                    LedgerRow(
                        account_id=account_id, project_id=project_id, currency=currency,
                        project_currency=project_currency, date=day, project_rate=rate,
                        amount=value,
                    )
                )
        sub_p[currency] = sub_p.get(currency, ZERO) + values["primary"]
        sub_s[currency] = sub_s.get(currency, ZERO) + values["secondary"]
        tot_p += converted["primary"] or ZERO
        tot_s += converted["secondary"] or ZERO
        found.append((txn_id, day, project_id, description, payee, account_id, currency,
                      values, converted, target))

    meta = rc.meta("entries")
    if not rc.complete:
        return EntriesReport(**meta)

    page = found[f.offset: f.offset + f.limit]
    others: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = {}
    if page:
        rows = await rc.ctx.db.execute(
            select(TransactionLine.transaction_id, Account.id, Account.name)
            .join(Account, Account.id == TransactionLine.account_id)
            .where(TransactionLine.transaction_id.in_({p[0] for p in page}))
            .order_by(Account.code)
        )
        for txn_id, account_id, name in rows.all():
            others.setdefault(txn_id, []).append((account_id, name))

    def other_names(txn_id, account_id) -> str:
        found_names = list(dict.fromkeys(n for a, n in others.get(txn_id, []) if a != account_id))
        return "Split" if len(found_names) > 1 else "".join(found_names)

    # figures shown in several currencies have no total (as entered, or projects in their own differing currencies)
    several = len({target for *_, target in found}) > 1
    out = []
    for t, d, p, desc, payee, a, c, v, conv, target in page:
        amount = two(v["primary"], v["secondary"], c)
        cp, cs = conv["primary"], conv["secondary"]
        shown = None if cp is None or cs is None else two(cp, cs, target)
        out.append(
            EntryRow(
                transaction_id=t, date=d, project_id=p, project_name=projects[p].name,
                description=desc, payee=payee, account_id=a, account_name=names[a],
                other_accounts=other_names(t, a), currency=c,
                primary=amount[0], secondary=amount[1], amount=amount[2],
                converted_primary=shown and shown[0], converted_secondary=shown and shown[1],
                converted=shown and shown[2],
            )
        )
    subtotals = []
    for c in sorted(sub_p):
        sp, ss, st = two(sub_p[c], sub_s[c], c)
        subtotals.append(CurrencySubtotal(currency=c, primary=sp, secondary=ss, amount=st))
    # as entered with one currency and none named: the total is in that currency
    code = rc.currency or (
        next(iter(sub_p)) if rc.converter.mode == "entered" and len(sub_p) == 1 else ""
    )
    tp, ts, tt = two(clean(tot_p), clean(tot_s), code)
    return EntriesReport(
        **meta, entries=out, subtotals=subtotals,
        total_primary=None if several else tp, total_secondary=None if several else ts,
        total=None if several else tt, total_entries=len(found),
    )


async def exchange_difference(rc: ReportContext, f: EntryFilter) -> FxDifferenceReport:
    """Per transaction currency: assets less liabilities at closing value against movement value."""
    _name_currency(rc, f)
    types = {a.id: a.type for a in rc.accounts}
    rows = await ledger_rows(
        rc.ctx.db, household_id=rc.ctx.household_id, view=rc.view, project_ids=rc.project_ids,
        date_to=rc.params.date_to, account_types=[AccountType.asset, AccountType.liability],
    )
    col = Col(key="total", label="Total", kind="total", date_to=rc.params.date_to,
              project_id=f.project_id, txn_currency=f.txn_currency, currency=rc.currency)
    held: dict[tuple[str, str], list[Decimal]] = {}
    for row in rows:
        if not col.covers(row, since=False):
            continue
        sign = 1 if types[row.account_id] is AccountType.asset else -1
        target = rc.converter.target_for(row.currency, row.project_currency)
        slot = held.setdefault((row.currency, target), [ZERO, ZERO])
        slot[0] += sign * row.amount
        slot[1] += sign * (rc.converter.movement(row) or ZERO)

    out = []
    for (currency, target), (balance, at_movement) in sorted(held.items()):
        at_closing = rc.converter.closing(balance, currency, target, rc.params.date_to) or ZERO
        out.append(
            FxDifferenceRow(
                currency=currency, balance=clean(balance), at_movement=clean(at_movement),
                at_closing=clean(at_closing), difference=clean(at_closing - at_movement),
            )
        )
    meta = rc.meta("exchange-difference")
    if not rc.complete:
        return FxDifferenceReport(**meta)
    return FxDifferenceReport(
        **meta, rows=out, total=clean(sum((r.difference for r in out), ZERO))
    )
