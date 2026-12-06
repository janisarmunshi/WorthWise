"""A daily exchange-rate feed: every currency against the US dollar, kept as global rates.

Global rates (no household) are visible to every organisation and lose to a rate an organisation
entered itself. The feed is read from a public endpoint that needs no key and is sent nothing.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.currency import Currency, ExchangeRate
from app.db.seed import FEED_BASE

log = logging.getLogger(__name__)
SOURCE = "feed"


class FeedError(RuntimeError):
    pass


def parse(payload: dict) -> tuple[date, dict[str, Decimal]]:
    """The day and the per-dollar rates from the feed's JSON; refuses anything that does not look right."""
    if payload.get("result") not in (None, "success"):
        raise FeedError("the rate feed reported an error")
    raw = payload.get("rates")
    if not isinstance(raw, dict) or not raw:
        raise FeedError("the rate feed sent no rates")
    stamp = payload.get("time_last_update_unix")
    day = datetime.fromtimestamp(stamp, UTC).date() if isinstance(stamp, (int, float)) else datetime.now(UTC).date()
    rates: dict[str, Decimal] = {}
    for code, value in raw.items():
        try:
            rate = Decimal(str(value))
        except InvalidOperation:
            continue
        if isinstance(code, str) and len(code) == 3 and rate > 0:
            rates[code.upper()] = rate
    if FEED_BASE not in rates and len(rates) < 5:
        raise FeedError("the rate feed sent too few rates")
    return day, rates


async def fetch(client: httpx.AsyncClient | None = None) -> tuple[date, dict[str, Decimal]]:
    async def get(c: httpx.AsyncClient) -> dict:
        resp = await c.get(settings.rate_feed_url, timeout=20)
        resp.raise_for_status()
        return resp.json()

    try:
        if client is not None:
            return parse(await get(client))
        async with httpx.AsyncClient(headers={"User-Agent": "worthwise-rate-feed"}) as c:
            return parse(await get(c))
    except (httpx.HTTPError, ValueError) as exc:
        raise FeedError(f"could not read the rate feed: {exc}") from exc


async def store(db: AsyncSession, day: date, rates: dict[str, Decimal]) -> int:
    """Write the day's rates for the currencies the app knows, skipping any already stored."""
    known = set((await db.execute(select(Currency.code))).scalars())
    have = set(
        (
            await db.execute(
                select(ExchangeRate.quote_currency).where(
                    ExchangeRate.household_id.is_(None), ExchangeRate.base_currency == FEED_BASE,
                    ExchangeRate.as_of_date == day, ExchangeRate.source == SOURCE,
                )
            )
        ).scalars()
    )
    added = 0
    for code, rate in rates.items():
        if code == FEED_BASE or code not in known or code in have:
            continue
        db.add(ExchangeRate(household_id=None, base_currency=FEED_BASE, quote_currency=code, rate=rate, as_of_date=day, source=SOURCE))
        added += 1
    await db.flush()
    return added


async def already_have(db: AsyncSession, day: date) -> bool:
    return (
        await db.execute(
            select(ExchangeRate.id).where(
                ExchangeRate.household_id.is_(None), ExchangeRate.source == SOURCE, ExchangeRate.as_of_date >= day
            ).limit(1)
        )
    ).first() is not None
