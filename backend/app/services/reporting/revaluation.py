"""Revaluation of foreign-currency balances: what each one was booked at and what it is worth now.

For every asset or liability holding money in a currency other than the reporting currency:

* *booked*: the balance at the rates of the days its entries were made (the movement value);
* *worth now*: the balance at the rate on the report date (the closing value);
* the difference is the unrealised exchange gain or loss. A rise in a foreign asset is a gain; a rise
  in a foreign debt is a loss.

The total equals the balance sheet's "Exchange difference" line. Nothing is posted to the books.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.models.enums import AccountType
from app.services.reporting.context import ReportContext, clean
from app.services.reporting.query import ledger_rows
from app.services.reporting.values import ZERO


@dataclass
class Revalued:
    account_id: uuid.UUID
    code: str
    name: str
    type: str
    currency: str
    balance: Decimal
    booked: Decimal | None
    rate: Decimal | None
    worth_now: Decimal | None
    gain: Decimal | None


async def revaluation(rc: ReportContext) -> tuple[str, list[Revalued]]:
    """``(reporting currency, rows)``; a row's figures are None when a rate is missing."""
    target = rc.converter.target
    assert target is not None, "revaluation needs a reporting currency"
    rows = await ledger_rows(
        rc.ctx.db, household_id=rc.ctx.household_id, view=rc.view, project_ids=rc.project_ids,
        date_to=rc.params.date_to, account_types=(AccountType.asset, AccountType.liability),
    )
    held: dict[tuple[uuid.UUID, str], list] = {}
    for row in rows:
        if row.currency == target:
            continue
        acc = held.setdefault((row.account_id, row.currency), [ZERO, ZERO, False])
        acc[0] += row.amount
        value = rc.converter.movement(row)
        if value is None:
            acc[2] = True
        else:
            acc[1] += value
    by_id = {a.id: a for a in rc.accounts}
    out: list[Revalued] = []
    for (account_id, currency), (balance, booked, incomplete) in held.items():
        balance = clean(balance)
        account = by_id[account_id]
        if balance == 0 and clean(booked) == 0:
            continue
        rate = rc.converter.book.lookup(currency, target, rc.params.date_to)
        if rate is None:
            rc.converter.missing.setdefault((currency, target), rc.params.date_to)
        now = clean(balance * rate) if rate is not None else None
        booked_value = None if incomplete else clean(booked)
        gain = None
        if now is not None and booked_value is not None:
            gain = clean(now - booked_value) if account.type == AccountType.asset else clean(booked_value - now)
        out.append(Revalued(
            account_id=account_id, code=rc.ctx.shown_code(account.code), name=account.name, type=account.type.value, currency=currency,
            balance=balance, booked=booked_value, rate=rate, worth_now=now, gain=gain,
        ))
    out.sort(key=lambda r: (r.type != "asset", by_id[r.account_id].code, r.currency))
    return target, out
