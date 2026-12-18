"""Currency conversion rules (design 7.3 and 14). Pure.

*Movement value* converts a line through its project currency (by the stored rate) to the target.
*Closing value* converts a balance held in one transaction currency straight to the target.
A rate the table lacks is never guessed: the method returns ``None`` and remembers what is needed.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from app.services.rates import RateBook

ZERO = Decimal("0")

Mode = Literal["entered", "project", "convert"]


@dataclass(frozen=True)
class LedgerRow:
    """Posted lines grouped by account, project, currency, date and stored rate.

    ``amount`` is in ``currency``, signed on the natural side of the account's type, in the
    caller's visible amounts.
    """

    account_id: uuid.UUID
    project_id: uuid.UUID
    currency: str
    project_currency: str
    date: date
    project_rate: Decimal | None
    amount: Decimal
    payee_key: str | None = None


@dataclass
class Converter:
    book: RateBook
    target: str | None
    mode: Mode
    #: (from, to) -> earliest date a rate is needed on
    missing: dict[tuple[str, str], date] = field(default_factory=dict)

    def target_for(self, currency: str, project_currency: str) -> str:
        if self.mode == "convert":
            assert self.target is not None
            return self.target
        return project_currency if self.mode == "project" else currency

    def _rate(self, base: str, quote: str, on: date) -> Decimal | None:
        rate = self.book.lookup(base, quote, on)
        if rate is None:
            key = (base, quote)
            self.missing[key] = min(on, self.missing.get(key, on))
        return rate

    def movement(self, row: LedgerRow, target: str | None = None) -> Decimal | None:
        """``target``: the currency to show it in, when not the view's own (a project's column)."""
        if row.amount == 0:
            return ZERO
        target = target or self.target_for(row.currency, row.project_currency)
        if target == row.currency:
            return row.amount
        if row.currency == row.project_currency:
            in_project = row.amount
        else:
            rate = row.project_rate
            if rate is None:  # posted before rates were stored
                rate = self._rate(row.currency, row.project_currency, row.date)
                if rate is None:
                    return None
            in_project = row.amount * rate
        if target == row.project_currency:
            return in_project
        rate = self._rate(row.project_currency, target, row.date)
        return None if rate is None else in_project * rate

    def closing(self, amount: Decimal, currency: str, target: str, on: date) -> Decimal | None:
        if amount == 0:
            return ZERO
        if currency == target:
            return amount
        rate = self._rate(currency, target, on)
        return None if rate is None else amount * rate
