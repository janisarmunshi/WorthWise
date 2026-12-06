"""The rates table in memory.

Every rate has a "valid from" date and applies until a newer one. Lookup for a pair on a date:

1. only rates valid from that date or earlier count;
2. household rates beat global ones;
3. between the direct and the inverse pair, the newer valid-from wins (direct on a tie);
4. when neither exists, the amount goes through the household base currency, leg by leg.

One request loads the table once (``load_rate_book``) and resolves everything in memory.
"""

from __future__ import annotations

import uuid
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.seed import FEED_BASE
from app.models.currency import ExchangeRate
from app.services.currencies import household_settings

ONE = Decimal(1)

# The daily feed quotes every currency against one base (``FEED_BASE``), so a pair no one entered can
# still be worked out through it (after the direct rate and the household's own base are tried).


@dataclass(frozen=True)
class RateRow:
    base: str
    quote: str
    rate: Decimal
    as_of: date
    household: bool


@dataclass(frozen=True)
class Resolved:
    rate: Decimal
    as_of: date
    inverted: bool


class RateBook:
    def __init__(self, rows: Iterable[RateRow], bridge: str | None):
        self.bridge = bridge.upper() if bridge else None
        grouped: dict[tuple[str, str, bool], list[tuple[date, Decimal]]] = {}
        for r in rows:
            grouped.setdefault((r.base.upper(), r.quote.upper(), r.household), []).append(
                (r.as_of, r.rate)
            )
        self._rows = {key: sorted(values) for key, values in grouped.items()}

    def _latest(self, base: str, quote: str, household: bool, on: date):
        values = self._rows.get((base, quote, household))
        if not values:
            return None
        i = bisect_right(values, on, key=lambda v: v[0])
        return values[i - 1] if i else None

    def _pair(self, base: str, quote: str, on: date) -> Resolved | None:
        for household in (True, False):
            direct = self._latest(base, quote, household, on)
            inverse = self._latest(quote, base, household, on)
            if inverse is not None and inverse[1] == 0:
                inverse = None
            if inverse is not None and (direct is None or inverse[0] > direct[0]):
                return Resolved(rate=ONE / inverse[1], as_of=inverse[0], inverted=True)
            if direct is not None:
                return Resolved(rate=direct[1], as_of=direct[0], inverted=False)
        return None

    def resolve(self, base: str, quote: str, on: date) -> Resolved | None:
        base, quote = base.upper(), quote.upper()
        if base == quote:
            return Resolved(rate=ONE, as_of=on, inverted=False)
        found = self._pair(base, quote, on)
        if found is not None:
            return found
        via = self._through(base, quote, self.bridge, on) if self.bridge not in (None, base, quote) else None
        if via is not None:
            return via
        if FEED_BASE in (base, quote):
            return None
        return self._through(base, quote, FEED_BASE, on)

    def _through(self, base: str, quote: str, middle: str, on: date) -> Resolved | None:
        first = self._pair(base, middle, on)
        second = self._pair(middle, quote, on)
        if first is None or second is None:
            return None
        return Resolved(rate=first.rate * second.rate, as_of=min(first.as_of, second.as_of), inverted=False)

    def lookup(self, base: str, quote: str, on: date) -> Decimal | None:
        found = self.resolve(base, quote, on)
        return found.rate if found is not None else None


async def load_rate_book(db: AsyncSession, household_id: uuid.UUID | None) -> RateBook:
    """Every rate the household can see, in one query."""
    scope = ExchangeRate.household_id.is_(None)
    if household_id is not None:
        scope = or_(scope, ExchangeRate.household_id == household_id)
    rows = (
        await db.execute(
            select(
                ExchangeRate.base_currency,
                ExchangeRate.quote_currency,
                ExchangeRate.rate,
                ExchangeRate.as_of_date,
                ExchangeRate.household_id,
            ).where(scope)
        )
    ).all()
    bridge = None
    if household_id is not None:
        bridge = (await household_settings(db, household_id)).base_currency
    return RateBook(
        (RateRow(b, q, rate, as_of, hh is not None) for b, q, rate, as_of, hh in rows), bridge
    )
