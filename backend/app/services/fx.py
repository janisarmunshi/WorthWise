"""Foreign-exchange conversion using dated rates.

Lookup rule: for a conversion ``from -> to`` on a given date, use the rate row with the **greatest
``as_of_date`` on or before** that date (so historical transactions convert at the rate that was
in effect then). Household-specific rates take precedence over the global feed; a direct rate is
preferred, otherwise the inverse of the opposite pair is used.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.currency import ExchangeRate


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
    """Find the effective ``base -> quote`` rate on or before ``on_date``."""
    base, quote = base.upper(), quote.upper()
    if base == quote:
        return ResolvedRate(rate=Decimal(1), as_of_date=on_date, inverted=False)

    # Direct pair (base -> quote).
    direct = await _best_rate(session, base, quote, on_date, household_id)
    if direct is not None:
        return ResolvedRate(rate=direct.rate, as_of_date=direct.as_of_date, inverted=False)

    # Inverse pair (quote -> base), used reciprocally.
    inverse = await _best_rate(session, quote, base, on_date, household_id)
    if inverse is not None and inverse.rate != 0:
        return ResolvedRate(
            rate=Decimal(1) / inverse.rate,
            as_of_date=inverse.as_of_date,
            inverted=True,
        )

    raise RateNotFoundError(f"no rate for {base}->{quote} on or before {on_date}")


async def _best_rate(
    session: AsyncSession,
    base: str,
    quote: str,
    on_date: date,
    household_id,
) -> ExchangeRate | None:
    """Most recent rate for an exact pair, preferring household rates over the global feed."""
    stmt = (
        select(ExchangeRate)
        .where(
            ExchangeRate.base_currency == base,
            ExchangeRate.quote_currency == quote,
            ExchangeRate.as_of_date <= on_date,
            or_(
                ExchangeRate.household_id == household_id,
                ExchangeRate.household_id.is_(None),
            ),
        )
        # household-specific (NULLS LAST) first, then most recent date.
        .order_by(
            and_(ExchangeRate.household_id.is_(None)).asc(),
            ExchangeRate.as_of_date.desc(),
        )
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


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
