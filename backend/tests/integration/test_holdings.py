"""Investments: trades post to the ledger, gains follow FIFO, the portfolio adds it up."""

from datetime import date
from decimal import Decimal

from app.api.v1 import holdings as holdings_api
from tests.integration.helpers import API, add_rate, book, make_org

D = Decimal


async def _setup(client, monkeypatch, today=date(2026, 12, 6)):
    monkeypatch.setattr(holdings_api, "_today", lambda: today)
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.post(f"{API}/holdings", json={"name": "Infosys", "kind": "stock", "project_id": b["project"], "currency": "USD", "symbol": "INFY"}, headers=own)
    assert r.status_code == 201, r.text
    return own, b, r.json()


async def _trade(client, own, hid, **body):
    r = await client.post(f"{API}/holdings/{hid}/trades", json=body, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_holding_gets_its_own_ledger_account_under_investments(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch)
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    acc = accounts[h["account_id"]]
    assert acc["name"] == "Infosys" and acc["currency"] == "USD"
    assert accounts[acc["parent_account_id"]]["code"] == "1200"
    prop = await client.post(f"{API}/holdings", json={"name": "Flat", "kind": "property", "project_id": b["project"], "currency": "USD"}, headers=own)
    assert accounts.get(prop.json()["account_id"]) is None  # created after the listing: parent is Fixed Assets
    again = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert again[again[prop.json()["account_id"]]["parent_account_id"]]["code"] == "1400"


async def test_buy_sell_and_dividend_post_the_right_entries_and_gains(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch)
    hid = h["id"]
    await _trade(client, own, hid, kind="buy", on="2026-01-10", units="10", amount="1000", pay_account_id=b["cash"])
    await _trade(client, own, hid, kind="buy", on="2026-03-10", units="10", amount="1500", pay_account_id=b["cash"])
    detail = await _trade(client, own, hid, kind="sell", on="2026-09-01", units="15", amount="2400", pay_account_id=b["cash"])
    assert D(detail["units"]) == 5 and D(detail["cost"]) == D("750.00") and D(detail["realised"]) == D("650.00")
    sell = next(t for t in detail["trades"] if t["kind"] == "sell")
    assert D(sell["gain"]) == D("650.00")
    div = await _trade(client, own, hid, kind="dividend", on="2026-10-01", amount="50", pay_account_id=b["cash"])
    assert D(div["income"]) == 50
    txns = {t["description"]: t for t in (await client.get(f"{API}/transactions", headers=own)).json()}
    sale = txns["Sold 15 Infosys"]
    accts = {a["id"]: a["name"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    seen = {accts[ln["account_id"]]: (ln["direction"], D(ln["amount"])) for ln in sale["lines"]}
    assert seen["Infosys"] == ("credit", D("1750.00")) and seen["Realised gains and losses"] == ("credit", D("650.00"))
    assert seen[accts[b["cash"]]] == ("debit", D("2400.00"))
    # the holding's account carries exactly the cost of what is left
    acc = next(a for a in (await client.get(f"{API}/accounts", headers=own)).json() if a["id"] == h["account_id"])
    assert D(acc["current_balance"]) == D("750.00")


async def test_a_loss_is_a_debit_to_the_gains_account_and_overselling_is_refused(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch)
    hid = h["id"]
    await _trade(client, own, hid, kind="buy", on="2026-01-10", units="10", amount="1000", pay_account_id=b["cash"])
    d = await _trade(client, own, hid, kind="sell", on="2026-02-10", units="10", amount="700", pay_account_id=b["cash"])
    assert D(d["realised"]) == D("-300.00") and D(d["units"]) == 0
    over = await client.post(f"{API}/holdings/{hid}/trades", json={"kind": "sell", "on": "2026-03-01", "units": "1", "amount": "70", "pay_account_id": b["cash"]}, headers=own)
    assert over.status_code == 422 and "only" in over.json()["detail"]
    early = await client.post(f"{API}/holdings/{hid}/trades", json={"kind": "buy", "on": "2026-01-01", "units": "1", "amount": "70", "pay_account_id": b["cash"]}, headers=own)
    assert early.status_code == 422 and "date order" in early.json()["detail"]
    nopay = await client.post(f"{API}/holdings/{hid}/trades", json={"kind": "buy", "on": "2026-04-01", "units": "1", "amount": "70"}, headers=own)
    assert nopay.status_code == 422


async def test_prices_give_market_value_unrealised_gain_and_xirr(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch, today=date(2027, 1, 1))
    hid = h["id"]
    await _trade(client, own, hid, kind="buy", on="2026-01-01", units="10", amount="1000", pay_account_id=b["cash"])
    assert (await client.get(f"{API}/holdings/{hid}", headers=own)).json()["market_value"] is None
    r = await client.post(f"{API}/holdings/{hid}/prices", json={"as_of": "2026-12-31", "price": "110"}, headers=own)
    d = r.json()
    assert D(d["market_value"]) == D("1100.00") and D(d["unrealised"]) == D("100.00") and d["price_date"] == "2026-12-31"
    assert abs(d["xirr"] - 0.10) < 0.001
    await client.post(f"{API}/holdings/{hid}/prices", json={"as_of": "2026-12-31", "price": "120"}, headers=own)  # same day: corrected
    prices = (await client.get(f"{API}/holdings/{hid}", headers=own)).json()["prices"]
    assert len(prices) == 1 and D(prices[0]["price"]) == 120


async def test_portfolio_converts_and_the_gains_report_splits_short_and_long(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch, today=date(2027, 6, 1))
    hid = h["id"]
    await _trade(client, own, hid, kind="buy", on="2026-01-01", units="10", amount="1000", pay_account_id=b["cash"])
    await _trade(client, own, hid, kind="buy", on="2027-02-01", units="10", amount="1200", pay_account_id=b["cash"])
    await _trade(client, own, hid, kind="sell", on="2027-03-01", units="10", amount="1500", pay_account_id=b["cash"])  # the 2026 lot: long
    await _trade(client, own, hid, kind="sell", on="2027-05-01", units="5", amount="700", pay_account_id=b["cash"])  # the 2027 lot: short
    await client.post(f"{API}/holdings/{hid}/prices", json={"as_of": "2027-05-30", "price": "150"}, headers=own)
    rep = (await client.get(f"{API}/portfolio/gains", params={"date_from": "2027-01-01"}, headers=own)).json()
    assert [(r["term"], D(r["gain"])) for r in rep["rows"]] == [("long", D("500.00")), ("short", D("100.00"))]
    assert D(rep["long_total"]) == 500 and D(rep["short_total"]) == 100
    narrow = (await client.get(f"{API}/portfolio/gains", params={"date_from": "2027-04-01"}, headers=own)).json()
    assert len(narrow["rows"]) == 1
    pf = (await client.get(f"{API}/portfolio", headers=own)).json()
    assert pf["currency"] == "USD" and D(pf["value"]) == D("750.00") and D(pf["cost"]) == D("600.00") and D(pf["unrealised"]) == D("150.00")
    assert pf["allocation"][0]["kind"] == "stock" and pf["allocation"][0]["percent"] == 100.0 and pf["unpriced"] == []


async def test_a_holding_in_another_currency_needs_a_rate_for_the_portfolio(env, monkeypatch):
    client, _, _ = env
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 12, 6))
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "UAE", "AED")
    h = (await client.post(f"{API}/holdings", json={"name": "Gold", "kind": "gold", "project_id": b["project"], "currency": "AED"}, headers=own)).json()
    await _trade(client, own, h["id"], kind="buy", on="2026-01-01", units="10", amount="2000", pay_account_id=b["cash"])
    await client.post(f"{API}/holdings/{h['id']}/prices", json={"as_of": "2026-12-01", "price": "250"}, headers=own)
    gap = (await client.get(f"{API}/portfolio", headers=own)).json()
    assert gap["missing_rates"] == ["AED to INR"] and D(gap["value"]) == 0
    await add_rate(client, own, "AED", "INR", "23", "2026-01-01")
    pf = (await client.get(f"{API}/portfolio", headers=own)).json()
    assert D(pf["value"]) == D("57500.00") and D(pf["cost"]) == D("46000.00") and pf["missing_rates"] == []


async def test_a_holding_with_trades_cannot_be_removed(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch)
    spare = (await client.post(f"{API}/holdings", json={"name": "Spare", "kind": "bond", "project_id": b["project"], "currency": "USD"}, headers=own)).json()
    assert (await client.delete(f"{API}/holdings/{spare['id']}", headers=own)).status_code == 204
    await _trade(client, own, h["id"], kind="buy", on="2026-01-10", units="1", amount="10", pay_account_id=b["cash"])
    assert (await client.delete(f"{API}/holdings/{h['id']}", headers=own)).status_code == 409


async def test_a_trade_refuses_a_pay_account_that_is_not_a_bank_or_card(env, monkeypatch):
    client, _, _ = env
    own, b, h = await _setup(client, monkeypatch)
    for body in (
        {"kind": "buy", "on": "2026-01-10", "units": "10", "amount": "1000", "pay_account_id": b["expense"]},
        {"kind": "dividend", "on": "2026-01-10", "amount": "50", "pay_account_id": b["expense"]},
    ):
        r = await client.post(f"{API}/holdings/{h['id']}/trades", json=body, headers=own)
        assert r.status_code == 422, r.text
    detail = (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()
    assert detail["trades"] == []
