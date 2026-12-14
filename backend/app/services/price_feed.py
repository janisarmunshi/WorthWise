"""Daily prices for holdings set to fetch them: mutual fund NAVs from AMFI, coin prices from CoinGecko.

Codes are gathered across every organisation and fetched together, so the sources learn only which
public codes someone follows, never who or how much. A price someone entered by hand for the same day
is never overwritten.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import select

from app.core import db as core_db
from app.core.config import settings
from app.db.seed import AMFI_CURRENCY
from app.models.holding import Holding, HoldingPrice

log = logging.getLogger(__name__)
SOURCE = "feed"
AMFI, COINGECKO = "amfi", "coingecko"
HEADERS = {"User-Agent": "worthwise-price-feed"}


class FeedError(RuntimeError):
    pass


@dataclass(frozen=True)
class Wanted:
    holding_id: uuid.UUID
    household_id: uuid.UUID
    source: str
    code: str
    currency: str


def parse_amfi(text: str) -> dict[str, tuple[date, Decimal]]:
    """``{scheme code: (NAV date, NAV)}`` from AMFI's ``NAVAll.txt``.

    Data lines are ``code;isin;isin;name;nav;dd-Mon-yyyy``; headings and blank lines are skipped, and so
    are schemes with no NAV ("N.A.").
    """
    out: dict[str, tuple[date, Decimal]] = {}
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 6 or not parts[0].isdigit():
            continue
        try:
            nav = Decimal(parts[4])
            day = datetime.strptime(parts[5], "%d-%b-%Y").date()
        except (InvalidOperation, ValueError):
            continue
        if nav > 0:
            out[parts[0]] = (day, nav)
    if not out:
        raise FeedError("the AMFI file had no prices")
    return out


def parse_coingecko(payload: object) -> dict[tuple[str, str], Decimal]:
    """``{(coin id, currency code): price}`` from CoinGecko's ``simple/price`` answer."""
    if not isinstance(payload, dict):
        raise FeedError("CoinGecko sent an unexpected answer")
    out: dict[tuple[str, str], Decimal] = {}
    for coin, prices in payload.items():
        if not isinstance(prices, dict):
            continue
        for cur, value in prices.items():
            try:
                price = Decimal(str(value))
            except InvalidOperation:
                continue
            if price > 0:
                out[(str(coin), str(cur).upper())] = price
    return out


async def _wanted() -> list[Wanted]:
    async with core_db.system_session() as s:
        rows = (
            await s.execute(
                select(Holding.id, Holding.household_id, Holding.price_source, Holding.symbol, Holding.currency)
                .where(Holding.price_source.is_not(None), Holding.symbol.is_not(None))
            )
        ).all()
    return [Wanted(r[0], r[1], r[2], r[3].strip(), r[4]) for r in rows if r[3] and r[3].strip()]


async def fetch(wanted: list[Wanted], client: httpx.AsyncClient) -> dict[uuid.UUID, tuple[date, Decimal]]:
    """The price and its day for each wanted holding the sources could price."""
    found: dict[uuid.UUID, tuple[date, Decimal]] = {}
    amfi = [w for w in wanted if w.source == AMFI and w.currency == AMFI_CURRENCY]
    if amfi:
        try:
            resp = await client.get(settings.amfi_nav_url, timeout=60)
            resp.raise_for_status()
            navs = parse_amfi(resp.text)
            for w in amfi:
                if w.code in navs:
                    found[w.holding_id] = navs[w.code]
        except (httpx.HTTPError, FeedError) as exc:
            log.warning("AMFI prices not fetched: %s", exc)
    coins = [w for w in wanted if w.source == COINGECKO]
    if coins:
        ids = sorted({w.code.lower() for w in coins})
        currencies = sorted({w.currency.lower() for w in coins})
        try:
            resp = await client.get(settings.coingecko_url, params={"ids": ",".join(ids), "vs_currencies": ",".join(currencies)}, timeout=30)
            resp.raise_for_status()
            prices = parse_coingecko(resp.json())
            today = datetime.now(UTC).date()
            for w in coins:
                p = prices.get((w.code.lower(), w.currency.upper()))
                if p is not None:
                    found[w.holding_id] = (today, p)
        except (httpx.HTTPError, ValueError, FeedError) as exc:
            log.warning("CoinGecko prices not fetched: %s", exc)
    return found


async def store(wanted: list[Wanted], found: dict[uuid.UUID, tuple[date, Decimal]]) -> int:
    """Write each fetched price into its organisation, under that organisation's row-level security."""
    by_household: dict[uuid.UUID, list[Wanted]] = {}
    for w in wanted:
        if w.holding_id in found:
            by_household.setdefault(w.household_id, []).append(w)
    written = 0
    for household_id, items in by_household.items():
        try:
            async with core_db.SessionFactory() as session, session.begin():
                await core_db.set_rls_context(session, household_id=str(household_id), user_id=None)
                for w in items:
                    day, price = found[w.holding_id]
                    same = (await session.execute(
                        select(HoldingPrice).where(HoldingPrice.holding_id == w.holding_id, HoldingPrice.as_of == day)
                    )).scalar_one_or_none()
                    if same is None:
                        session.add(HoldingPrice(household_id=household_id, holding_id=w.holding_id, as_of=day, price=price, source=SOURCE))
                        written += 1
                    elif same.source == SOURCE and same.price != price:
                        same.price = price
                        written += 1
                    # a price entered by hand for that day stays
        except Exception:  # noqa: BLE001 - one organisation must not stop the rest
            log.exception("storing fetched prices failed for household %s", household_id)
    return written


_last_run: date | None = None


async def run_daily(today: date | None = None, client: httpx.AsyncClient | None = None) -> int:
    """Fetch and store once a day (per server process); returns how many prices were written."""
    global _last_run
    today = today or datetime.now(UTC).date()
    if _last_run == today:
        return 0
    wanted = await _wanted()
    if wanted:
        if client is not None:
            found = await fetch(wanted, client)
        else:
            async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as c:
                found = await fetch(wanted, c)
        written = await store(wanted, found)
        if not found:
            return 0  # every source failed: try again on the next tick
    else:
        written = 0
    _last_run = today
    return written
