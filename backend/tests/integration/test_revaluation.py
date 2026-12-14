"""Revaluation: each foreign-currency balance at its booked rates and at the report date's rate."""

from decimal import Decimal

from tests.integration.helpers import API, add_rate, book, make_org
from tests.integration.test_statements import ok, post_lines, report, three_currency_books, value

D = Decimal


async def reval(client, headers, date_to="2026-12-31", **params):
    r = await client.get(f"{API}/reports/revaluation", params={"date_to": date_to, **params}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_foreign_asset_gains_when_its_currency_rises(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "A", "GHS")
    await add_rate(client, own, "GHS", "INR", "7", "2026-01-01")
    await add_rate(client, own, "GHS", "INR", "8", "2026-04-01")
    await ok(post_lines(client, own, b["project"], [(b["cash"], "debit", "100"), (b["income"], "credit", "100")], currency="GHS", day="2026-03-05"))
    r = await reval(client, own, date_to="2026-04-30")
    assert r["currency"] == "INR" and r["missing_rates"] == []
    (row,) = r["rows"]
    assert row["currency"] == "GHS" and D(row["balance"]) == 100
    assert D(row["booked"]) == 700 and D(row["rate"]) == 8 and D(row["worth_now"]) == 800 and D(row["gain"]) == 100
    assert D(r["total_gain"]) == 100
    # before the rate moved there is nothing to show as gain
    assert D((await reval(client, own, date_to="2026-03-31"))["total_gain"]) == 0


async def test_a_foreign_debt_loses_when_its_currency_rises(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "A", "GHS")
    await add_rate(client, own, "GHS", "INR", "7", "2026-01-01")
    await add_rate(client, own, "GHS", "INR", "8", "2026-04-01")
    await ok(post_lines(client, own, b["project"], [(b["expense"], "debit", "50"), (b["card"], "credit", "50")], currency="GHS", day="2026-03-05"))
    r = await reval(client, own, date_to="2026-04-30")
    (row,) = r["rows"]
    assert row["type"] == "liability" and D(row["gain"]) == -50 and D(r["gain_on_liabilities"]) == -50


async def test_total_matches_the_balance_sheet_exchange_difference(env):
    client, _, _ = env
    own, _, _, _ = await three_currency_books(client)
    r = await reval(client, own)
    bs = await report(client, own, "balance-sheet")
    assert abs(D(r["total_gain"]) - value(bs, "fx_difference")) <= D("0.01")
    assert {x["currency"] for x in r["rows"]} >= {"GHS", "AED"}


async def test_a_missing_rate_is_named_not_guessed(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "A", "GHS")
    await add_rate(client, own, "GHS", "INR", "7", "2026-01-01")
    await ok(post_lines(client, own, b["project"], [(b["cash"], "debit", "100"), (b["income"], "credit", "100")], currency="GHS", day="2026-03-05"))
    r = await reval(client, own, currency="EUR")
    assert r["currency"] == "EUR" and r["rows"][0]["gain"] is None
    assert any(m["to_currency"] == "EUR" for m in r["missing_rates"])
