"""Organisation currency, stored project rates, fixed-currency accounts."""

from decimal import Decimal

from sqlalchemy import select

from app.models.transaction import Transaction
from tests.integration.helpers import (
    API,
    add_rate,
    auth,
    book,
    make_account,
    make_org,
    make_project,
    post_txn,
)


async def _stored_rate(sessions, txn_id):
    async with sessions() as s:
        return (
            await s.execute(select(Transaction.project_rate).where(Transaction.id == txn_id))
        ).scalar_one()


async def test_new_org_has_no_currency_until_chosen(env):
    client, _, _ = env
    own, _org = await make_org(client, currency=None)
    r = await client.get(f"{API}/households/current/settings", headers=own)
    assert r.json()["base_currency"] is None
    r = await client.post(f"{API}/projects", json={"name": "P"}, headers=own)
    assert r.status_code == 409
    assert r.json()["detail"] == "choose the organisation's currency first"
    r = await client.put(
        f"{API}/households/current/base-currency", json={"base_currency": "kwd"}, headers=own
    )
    assert r.status_code == 200 and r.json() == {"base_currency": "KWD"}
    r = await client.post(f"{API}/projects", json={"name": "P"}, headers=own)
    assert r.status_code == 201 and r.json()["base_currency"] == "KWD"


async def test_unknown_currency_rejected(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    for url, body in (
        ("projects", {"name": "P", "base_currency": "ZZZ"}),
        ("accounts", {"name": "A", "type": "asset", "currency": "ZZZ"}),
    ):
        r = await client.post(f"{API}/{url}", json=body, headers=own)
        assert r.status_code == 422, url
        assert r.json()["detail"] == "unknown currency 'ZZZ'"


async def test_foreign_post_without_rate_refused_but_draft_allowed(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await post_txn(client, own, b, "100", currency="GHS", day="2026-03-05")
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "no exchange rate for GHS to USD on 2026-03-05; add it in Exchange rates"
    )
    r = await post_txn(client, own, b, "100", currency="GHS", day="2026-03-05", status="draft")
    assert r.status_code == 201
    draft = r.json()["id"]
    r = await client.post(f"{API}/transactions/{draft}/post", headers=own)
    assert r.status_code == 422


async def test_project_rate_is_stored_and_kept(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01")
    r = await post_txn(client, own, b, "100", currency="GHS", day="2026-03-05")
    assert r.status_code == 201, r.text
    txn = r.json()["id"]
    assert await _stored_rate(sessions, txn) == Decimal("0.1")
    await add_rate(client, own, "GHS", "USD", "0.5", "2026-03-01")
    assert await _stored_rate(sessions, txn) == Decimal("0.1")
    # posting an already posted entry again does not look the rate up again
    await client.post(f"{API}/transactions/{txn}/post", headers=own)
    assert await _stored_rate(sessions, txn) == Decimal("0.1")


async def test_same_currency_entry_has_no_stored_rate(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await post_txn(client, own, b, "5", currency="USD")
    assert await _stored_rate(sessions, r.json()["id"]) is None


async def test_reversal_copies_the_stored_rate(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01")
    txn = (await post_txn(client, own, b, "100", currency="GHS", day="2026-03-05")).json()["id"]
    await add_rate(client, own, "GHS", "USD", "0.5", "2026-04-01")
    r = await client.post(
        f"{API}/transactions/{txn}/reverse", json={"date": "2026-04-10"}, headers=own
    )
    assert r.status_code == 201, r.text
    assert await _stored_rate(sessions, r.json()["id"]) == Decimal("0.1")


async def test_reversal_of_older_entry_uses_the_original_date(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01")
    txn = (await post_txn(client, own, b, "100", currency="GHS", day="2026-03-05")).json()["id"]
    async with sessions() as s, s.begin():
        row = (await s.execute(select(Transaction).where(Transaction.id == txn))).scalar_one()
        row.project_rate = None  # as posted before this change
    await add_rate(client, own, "GHS", "USD", "0.5", "2026-04-01")
    r = await client.post(
        f"{API}/transactions/{txn}/reverse", json={"date": "2026-04-10"}, headers=own
    )
    assert await _stored_rate(sessions, r.json()["id"]) == Decimal("0.1")


async def test_fixed_currency_account_refuses_other_currency(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-01-01")
    fixed = await make_account(client, own, "GHS cash", "asset", currency="GHS")
    expected = f"'{fixed['code']} GHS cash' holds only GHS; this entry is in USD"
    r = await post_txn(client, own, b, "5", currency="USD", credit=fixed["id"])
    assert r.status_code == 422 and r.json()["detail"] == expected
    r = await post_txn(client, own, b, "5", currency="USD", credit=fixed["id"], status="draft")
    assert r.status_code == 422
    ok = await post_txn(client, own, b, "5", currency="GHS", credit=fixed["id"])
    assert ok.status_code == 201, ok.text
    body = {
        "project_id": b["project"], "date": "2026-03-05", "currency": "USD", "status": "posted",
        "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "5"},
            {"account_id": fixed["id"], "direction": "credit", "amount": "5"},
        ],
    }
    r = await client.post(f"{API}/transactions/{ok.json()['id']}/correct", json=body, headers=own)
    assert r.status_code == 422
    r = await client.post(
        f"{API}/transactions/import/confirm",
        json={
            "project_id": b["project"], "source_account_id": fixed["id"], "currency": "USD",
            "rows": [{"date": "2026-03-05", "amount": "-5", "payee_name": "x",
                      "account_id": b["expense"]}],
        },
        headers=own,
    )
    assert r.status_code == 422, r.text


async def test_account_cannot_be_fixed_to_a_conflicting_currency(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    await post_txn(client, own, b, "5", currency="USD")
    r = await client.patch(f"{API}/accounts/{b['cash']}", json={"currency": "GHS"}, headers=own)
    assert r.status_code == 409
    assert r.json()["detail"] == "this account has entries in USD; it cannot be fixed to GHS"


async def test_import_without_rate_is_refused_whole_and_lists_rows(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01")
    rows = [
        {"date": d, "amount": "-5", "payee_name": "x", "account_id": b["expense"]}
        for d in ("2026-03-05", "2026-02-05")
    ]
    r = await client.post(
        f"{API}/transactions/import/confirm",
        json={"project_id": b["project"], "source_account_id": b["cash"], "currency": "GHS",
              "rows": rows},
        headers=own,
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "no exchange rate for GHS to USD: row 2 (2026-02-05)"
    r = await client.get(f"{API}/transactions", headers=own)
    assert r.json() == []


async def test_opening_balance_uses_the_account_currency_and_needs_a_rate(env):
    client, sessions, _ = env
    own, _org = await make_org(client, currency="USD")
    await make_project(client, own, "Home")
    body = {"name": "GHS cash", "type": "asset", "currency": "GHS", "opening_balance": "10",
            "opening_as_of": "2026-03-05"}
    r = await client.post(f"{API}/accounts", json=body, headers=own)
    assert r.status_code == 422, r.text
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-03-01")
    r = await client.post(f"{API}/accounts", json=body, headers=own)
    assert r.status_code == 201, r.text
    async with sessions() as s:
        txn = (await s.execute(select(Transaction))).scalar_one()
    assert (txn.currency, txn.project_rate) == ("GHS", Decimal("0.1"))


async def test_project_currency_frozen_after_posting(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    b = await book(client, own)
    url = f"{API}/projects/{b['project']}"
    assert (await client.patch(url, json={"base_currency": "GHS"}, headers=own)).status_code == 200
    await client.patch(url, json={"base_currency": "USD"}, headers=own)
    await post_txn(client, own, b, "5", currency="USD")
    r = await client.patch(url, json={"base_currency": "GHS"}, headers=own)
    assert r.status_code == 409
    assert r.json()["detail"] == "a project with posted entries cannot change its currency"


async def test_report_currency_preference(env):
    client, _, _ = env
    own, _org = await make_org(client, currency="USD")
    r = await client.put(f"{API}/me/report-currency", json={"currency": "inr"}, headers=own)
    assert r.json() == {"currency": "INR"}
    r = await client.get(f"{API}/households/current/settings", headers=own)
    assert r.json()["report_currency"] == "INR"
    assert auth  # helper import used by other suites
