"""The daily rate feed: parsing, storing as global rates, the dollar bridge, and manual rates winning."""

from datetime import date
from decimal import Decimal

import pytest

from app.services import rate_feed
from app.services.rates import RateBook, RateRow
from tests.integration.helpers import API, add_rate, auth, dev, make_org

D = Decimal
PAYLOAD = {"result": "success", "time_last_update_unix": 1796515200, "rates": {"USD": 1, "INR": 83.5, "AED": 3.6725, "GHS": 12.1, "EUR": 0.92, "XXX": 0, "BAD": "x"}}


def test_the_feed_json_is_read_and_junk_is_dropped():
    day, rates = rate_feed.parse(PAYLOAD)
    assert day == date(2026, 12, 6) and rates["INR"] == D("83.5") and "XXX" not in rates and "BAD" not in rates
    with pytest.raises(rate_feed.FeedError):
        rate_feed.parse({"result": "error"})
    with pytest.raises(rate_feed.FeedError):
        rate_feed.parse({"result": "success", "rates": {}})


def book(*rows, bridge="INR"):
    return RateBook([RateRow(b, q, D(str(r)), date(2026, 12, 1), hh) for b, q, r, hh in rows], bridge)


def test_a_pair_nobody_entered_goes_through_the_dollar():
    feed = book(("USD", "AED", "3.6725", False), ("USD", "GHS", "12", False), bridge="INR")
    # AED to GHS: no direct rate, none through INR, so through USD: 1/3.6725 * 12
    assert abs(feed.lookup("AED", "GHS", date(2026, 12, 6)) - D("12") / D("3.6725")) < D("0.0000001")
    assert abs(feed.lookup("AED", "USD", date(2026, 12, 6)) - D(1) / D("3.6725")) < D("0.0000001")
    assert feed.lookup("AED", "EUR", date(2026, 12, 6)) is None


def test_the_household_bridge_and_manual_rates_win_over_the_dollar():
    rows = [("USD", "AED", "3.6725", False), ("USD", "INR", "83", False), ("AED", "INR", "23", True)]
    b = book(*rows, bridge="INR")
    assert b.lookup("AED", "INR", date(2026, 12, 6)) == D("23")  # the household's own rate, not 83/3.6725
    only_feed = book(("USD", "AED", "3.6725", False), ("USD", "INR", "83", False), bridge="INR")
    assert abs(only_feed.lookup("AED", "INR", date(2026, 12, 6)) - D("83") / D("3.6725")) < D("0.0000001")


async def test_refresh_stores_global_rates_once_and_reports_failures(env, monkeypatch):
    client, _, _ = env
    own, org = await make_org(client, currency="INR")

    async def fake():
        return rate_feed.parse(PAYLOAD)

    monkeypatch.setattr(rate_feed, "fetch", lambda client=None: fake())
    r = await client.post(f"{API}/exchange-rates/refresh", headers=own)
    assert r.status_code == 200 and r.json()["added"] >= 3 and r.json()["as_of"] == "2026-12-06"
    again = await client.post(f"{API}/exchange-rates/refresh", headers=own)
    assert again.json()["added"] == 0
    listed = (await client.get(f"{API}/exchange-rates", params={"base": "USD", "quote": "AED"}, headers=own)).json()
    assert len(listed) == 1 and listed[0]["is_global"] is True and D(listed[0]["rate"]) == D("3.6725")
    # another organisation sees the same global rates
    other, _ = await make_org(client, currency="USD")
    assert len((await client.get(f"{API}/exchange-rates", params={"base": "USD", "quote": "AED"}, headers=other)).json()) == 1

    async def broken():
        raise rate_feed.FeedError("could not read the rate feed: boom")

    monkeypatch.setattr(rate_feed, "fetch", lambda client=None: broken())
    bad = await client.post(f"{API}/exchange-rates/refresh", headers=own)
    assert bad.status_code == 502 and "boom" in bad.json()["detail"]
    assert (await client.post(f"{API}/exchange-rates/refresh", headers=auth(dev("v1", org, "viewer")))).status_code == 403


async def test_a_report_converts_through_the_feed_without_any_manual_rate(env, monkeypatch):
    from tests.integration.helpers import book, post_lines
    from tests.integration.test_statements import report, value

    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "UAE", "AED")

    async def fake():
        return rate_feed.parse(PAYLOAD)

    monkeypatch.setattr(rate_feed, "fetch", lambda client=None: fake())
    await client.post(f"{API}/exchange-rates/refresh", headers=own)
    r = await post_lines(client, own, b["project"], [(b["cash"], "debit", "100"), (b["income"], "credit", "100")], currency="AED", day="2026-12-06")
    assert r.status_code == 201, r.text
    rep = await report(client, own, "net-worth", date_from="2026-12-06", date_to="2026-12-06")
    assert rep["complete"] is True and rep["currency"] == "INR"
    assert abs(value(rep, "net_worth", "total:end") - D(100) * D("83.5") / D("3.6725")) < D("0.01")
    # feed rates count from the day they were fetched; entering the pair yourself takes over from the feed
    await add_rate(client, own, "AED", "INR", "23", "2026-11-01")
    own_rate = await report(client, own, "net-worth", date_from="2026-12-06", date_to="2026-12-06")
    assert value(own_rate, "net_worth", "total:end") == D("2300")
