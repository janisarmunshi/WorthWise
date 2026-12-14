"""The daily price feed: AMFI NAVs and CoinGecko prices land on the holdings set to fetch them, and a
price entered by hand is never overwritten. Sources are a MockTransport."""

from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.services import price_feed
from tests.integration.helpers import API, book, make_org

D = Decimal
AMFI_TEXT = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Large Cap Fund)

120716;INF209K01YN0;-;Some Large Cap Fund - Direct Growth;512.3456;12-Dec-2026
100001;INF000000001;-;A fund with no price;N.A.;12-Dec-2026
"""


def test_parse_amfi_skips_headings_and_missing_prices():
    navs = price_feed.parse_amfi(AMFI_TEXT)
    assert navs == {"120716": (date(2026, 12, 12), D("512.3456"))}
    with pytest.raises(price_feed.FeedError):
        price_feed.parse_amfi("nothing here")


def test_parse_coingecko():
    assert price_feed.parse_coingecko({"bitcoin": {"usd": 95000.5}, "junk": "x"}) == {("bitcoin", "USD"): D("95000.5")}


def _client(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if "amfi" in request.url.host:
            return httpx.Response(200, text=AMFI_TEXT)
        return httpx.Response(200, json={"bitcoin": {"usd": 95000.5}})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_daily_feed_prices_holdings_and_respects_hand_entered_prices(env, monkeypatch):
    client, _, app_sessions = env
    monkeypatch.setattr(price_feed.core_db, "SessionFactory", app_sessions)
    monkeypatch.setattr(price_feed, "_last_run", None)
    monkeypatch.setattr(price_feed, "AMFI_CURRENCY", "USD")  # this test organisation keeps USD
    monkeypatch.setattr(price_feed.settings, "amfi_nav_url", "https://www.amfiindia.com/spages/NAVAll.txt")
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)

    async def holding(**body):
        r = await client.post(f"{API}/holdings", json={"project_id": b["project"], "currency": "USD"} | body, headers=own)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    fund = await holding(name="Fund", kind="mutual_fund", symbol="120716", price_source="amfi")
    coin = await holding(name="Bitcoin", kind="crypto", symbol="bitcoin", price_source="coingecko")
    manual = await holding(name="Gold", kind="gold")
    # someone already typed a price for the fund on the NAV's day
    await client.post(f"{API}/holdings/{fund}/prices", json={"as_of": "2026-12-12", "price": "500"}, headers=own)

    calls: list[httpx.Request] = []
    async with _client(calls) as c:
        written = await price_feed.run_daily(date(2026, 12, 13), client=c)
    assert written == 1  # the coin; the fund's hand-entered price stays
    coin_call = next(r for r in calls if "coingecko" in r.url.host)
    assert coin_call.url.params["ids"] == "bitcoin" and coin_call.url.params["vs_currencies"] == "usd"

    f = (await client.get(f"{API}/holdings/{fund}", headers=own)).json()
    assert D(f["price"]) == D("500") and f["prices"][0]["source"] is None
    k = (await client.get(f"{API}/holdings/{coin}", headers=own)).json()
    assert D(k["price"]) == D("95000.5") and k["prices"][0]["source"] == "feed"
    assert (await client.get(f"{API}/holdings/{manual}", headers=own)).json()["prices"] == []

    # once a day
    async with _client(calls) as c:
        assert await price_feed.run_daily(date(2026, 12, 13), client=c) == 0
