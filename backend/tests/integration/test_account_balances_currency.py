"""Accounts-tab balances never add currencies (design section 12), and the cash flag."""

from decimal import Decimal

from tests.integration.helpers import (
    API,
    accounts_by_code,
    add_rate,
    book,
    make_account,
    make_org,
    post_txn,
)
from tests.integration.test_statements import ok

D = Decimal


async def _setup(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own, "Home", "GHS")
    await add_rate(client, own, "USD", "GHS", "10", "2026-01-01")
    await ok(post_txn(client, own, b, "100", currency="GHS", day="2026-03-05"))
    return own, b


async def test_single_currency_balance_keeps_its_currency(env):
    client, _, _ = env
    own, _b = await _setup(client)
    codes = await accounts_by_code(client, own)
    for code in ("1120", "1000"):
        account = codes[code]
        assert account["balance_currency"] == "GHS", code
        assert D(account["current_balance"]) == -100
        assert account["balance_approx"] is False and account["balance_mixed"] is False


async def test_mixed_balances_convert_to_the_readers_currency(env):
    client, _, _ = env
    own, b = await _setup(client)
    second = await make_account(client, own, "USD wallet", parent_account_id=b["codes"]["1100"])
    await ok(post_txn(client, own, b, "3", currency="USD", credit=second["id"]))
    codes = await accounts_by_code(client, own)
    heading = codes["1100"]
    assert heading["balance_currency"] == "USD" and heading["balance_approx"] is True
    assert D(heading["current_balance"]) == -13  # 100 GHS at 0.1, plus 3 USD
    assert codes["1120"]["balance_currency"] == "GHS"

    await client.put(f"{API}/me/report-currency", json={"currency": "INR"}, headers=own)
    heading = (await accounts_by_code(client, own))["1100"]
    assert heading["balance_mixed"] is True and heading["current_balance"] is None


async def test_amounts_in_two_currencies_do_not_cancel_when_deactivating(env):
    client, _, _ = env
    own, b = await _setup(client)
    extra = await make_account(client, own, "Float", parent_account_id=b["codes"]["1100"])
    await ok(post_txn(client, own, b, "5", currency="GHS", credit=extra["id"]))
    await ok(post_txn(client, own, b, "5", currency="USD", debit=extra["id"]))
    r = await client.patch(f"{API}/accounts/{extra['id']}", json={"is_active": False}, headers=own)
    assert r.status_code == 400
    assert r.json()["detail"] == "cannot deactivate an account with a non-zero balance"


async def test_cash_flag(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    codes = await accounts_by_code(client, own)
    assert codes["1100"]["is_cash"] is True and codes["1200"]["is_cash"] is False
    url = f"{API}/accounts/{codes['1200']['id']}"
    r = await client.patch(url, json={"is_cash": True}, headers=own)
    assert r.status_code == 200 and r.json()["is_cash"] is True
    r = await client.patch(
        f"{API}/accounts/{codes['5300']['id']}", json={"is_cash": True}, headers=own
    )
    assert r.status_code == 422
    assert "payment account" in r.json()["detail"]
    # a card or overdraft (liability) may be flagged; the seeded Credit Cards heading is
    assert codes["2100"]["is_cash"] is True
    r = await client.patch(f"{API}/accounts/{codes['2200']['id']}", json={"is_cash": True}, headers=own)
    assert r.status_code == 200 and r.json()["is_cash"] is True
    made = await make_account(client, own, "Wallet", "asset", is_cash=True)
    assert made["is_cash"] is True
