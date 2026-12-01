"""Foreign-exchange conversion using dated rates.

The lookup rules live in ``app.services.rates``; this keeps the single-conversion helper used by
``/exchange-rates/convert``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.services.rates import load_rate_book


class RateNotFoundError(LookupError):
    """No usable rate exists for the requested pair on or before the date."""


@dataclass(frozen=True)
class ResolvedRate:
    rate: Decimal
    as_of_date: date
    inverted: bool


async def resolve_rate(
    session: AsyncSession,
    *,
    base: str,
    quote: str,
    on_date: date,
    household_id=None,
) -> ResolvedRate:
    """Find the effective ``base -> quote`` rate on ``on_date``."""
    book = await load_rate_book(session, household_id)
    found = book.resolve(base, quote, on_date)
    if found is None:
        raise RateNotFoundError(
            f"no rate for {base.upper()}->{quote.upper()} on or before {on_date}"
        )
    return ResolvedRate(rate=found.rate, as_of_date=found.as_of, inverted=found.inverted)


async def convert(
    session: AsyncSession,
    *,
    amount: Decimal,
    base: str,
    quote: str,
    on_date: date,
    household_id=None,
) -> tuple[Decimal, ResolvedRate]:
    resolved = await resolve_rate(
        session, base=base, quote=quote, on_date=on_date, household_id=household_id
    )
    return amount * resolved.rate, resolved
