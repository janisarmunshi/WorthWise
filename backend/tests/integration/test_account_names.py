"""People who cannot open every project do not learn the names of accounts used only elsewhere.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from tests.integration.helpers import (
    API, EDITOR_PERMS, TEST_DB_URL, accounts_by_code, auth, make_account, post_lines, signed,
)
from tests.integration.test_currency_transfer import DAY, member, send, world

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def names(client, headers) -> set[str]:
    r = await client.get(f"{API}/accounts", params={"active_only": False}, headers=headers)
    assert r.status_code == 200, r.text
    return {a["name"] for a in r.json()}


async def test_a_bank_used_only_in_a_closed_project_is_not_listed(env):
    client, sysdb, _ = env
    w = await world(client)
    await send(client, w)
    helper = await member(client, sysdb, w, {w["house"]: "editor"})
    seen = await names(client, helper)
    assert "Barclays" not in seen and "House account" in seen
    # the House half of the transfer is balanced against Currency exchange, so it is listed; the fee
    # (Exchange loss and gain) is booked in Personal only, so it is not (see test_hidden_names)
    assert "Currency exchange" in seen and "Exchange loss and gain" not in seen
    # headings and accounts nobody has used yet stay available
    assert {"Assets", "Cash on Hand"} <= seen
    assert "Barclays" in await names(client, w["own"])
    both = await member(client, sysdb, w, {w["house"]: "editor", w["personal"]: "viewer"})
    assert "Barclays" in await names(client, both)


async def test_someone_with_no_project_sees_no_used_bank(env):
    client, sysdb, _ = env
    w = await world(client)
    await send(client, w)
    assert not {"Barclays", "House account"} & await names(client, await member(client, sysdb, w, {}))


async def test_the_heading_over_a_visible_account_stays(env):
    client, sysdb, _ = env
    w = await world(client)
    codes = await accounts_by_code(client, w["own"])
    top = await make_account(client, w["own"], "Ghana money", "asset")
    # used in the closed project first, then turned into a heading
    r = await post_lines(client, w["own"], w["personal"], currency="GBP", day=DAY,
                         lines=[(top["id"], "debit", "5"), (codes["5300"]["id"], "credit", "5")])
    assert r.status_code == 201, r.text
    child = await make_account(client, w["own"], "Site cash", parent_account_id=top["id"])
    helper = await member(client, sysdb, w, {w["house"]: "editor"})
    assert {"Ghana money", "Site cash"} <= await names(client, helper)
    assert child["parent_account_id"] == top["id"]


async def test_a_hidden_account_cannot_be_opened_changed_or_used(env):
    client, sysdb, _ = env
    w = await world(client)
    await send(client, w)
    codes = await accounts_by_code(client, w["own"])
    helper = await member(client, sysdb, w, {w["house"]: "editor"})
    sub = f"m-{uuid.uuid4().hex[:8]}"
    keeper = auth(signed(sub, org_id=w["org"], org_role="editor", permissions=[*EDITOR_PERMS, "account.manage"]))
    assert (await client.get(f"{API}/me", headers=keeper)).status_code == 200
    replies = [
        await client.get(f"{API}/accounts/{w['bank']}/ledger", headers=helper),
        await client.patch(f"{API}/accounts/{w['bank']}", json={"name": "Mine"}, headers=keeper),
        await client.post(f"{API}/accounts", json={"name": "Under", "parent_account_id": w["bank"]}, headers=keeper),
        await client.get(f"{API}/accounts/next-code", params={"parent_account_id": w["bank"]}, headers=keeper),
    ]
    assert [r.status_code for r in replies] == [404, 404, 400, 400]

    # posting to it would put it in their project, and so show its name
    for currency in ("GBP", "GHS"):
        r = await client.post(f"{API}/transactions", headers=helper, json={
            "project_id": w["house"], "date": DAY, "currency": currency, "status": "draft",
            "lines": [{"account_id": w["bank"], "direction": "credit", "amount": "1"},
                      {"account_id": codes["5300"]["id"], "direction": "debit", "amount": "1"}]})
        assert r.status_code == 400 and "projects you cannot open" in r.json()["detail"]
        replies.append(r)
    r = await client.post(f"{API}/recurring", headers=helper, json={
        "project_id": w["house"], "name": "Guard", "currency": "GHS", "mode": "post", "frequency": "monthly",
        "start_date": "2099-01-01",
        "lines": [{"account_id": w["bank"], "direction": "credit", "amount": "1"},
                  {"account_id": codes["5300"]["id"], "direction": "debit", "amount": "1"}]})
    assert r.status_code == 400 and "projects you cannot open" in r.json()["detail"]
    replies.append(r)
    assert not any("Barclays" in x.text for x in replies)


async def test_an_account_set_up_for_their_project_is_listed_before_its_first_entry(env):
    client, sysdb, _ = env
    w = await world(client)
    await send(client, w)
    codes = await accounts_by_code(client, w["own"])
    helper = await member(client, sysdb, w, {w["house"]: "editor"})
    assert "Barclays" not in await names(client, helper)
    r = await client.post(f"{API}/recurring", headers=w["own"], json={
        "project_id": w["house"], "name": "Guard", "currency": "GBP", "mode": "post", "frequency": "monthly",
        "start_date": "2099-01-01",
        "lines": [{"account_id": w["bank"], "direction": "credit", "amount": "1"},
                  {"account_id": codes["5300"]["id"], "direction": "debit", "amount": "1"}]})
    assert r.status_code == 201, r.text
    assert "Barclays" in await names(client, helper)


async def test_reports_do_not_name_it(env):
    client, sysdb, _ = env
    w = await world(client)
    await send(client, w)
    helper = await member(client, sysdb, w, {w["house"]: "viewer"})
    for name in ("trial-balance", "profit-loss", "balance-sheet", "cash-flow-statement", "revaluation"):
        r = await client.get(f"{API}/reports/{name}", headers=helper, params={
            "date_from": "2026-01-01", "date_to": "2026-12-31", "currency_view": "other", "currency": "GHS",
            "show_zero": True})
        assert r.status_code in (200, 403), f"{name}: {r.text}"
        assert "Barclays" not in r.text, name


async def test_full_amounts_in_one_project_do_not_open_bank_matching(env):
    client, sysdb, _ = env
    w = await world(client)
    await send(client, w)
    sub = f"m-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=w["org"], org_role="editor", permissions=[*EDITOR_PERMS, "transaction.view_shadow"]))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    r = await client.patch(f"{API}/members/{sub}/access", headers=w["own"], json={
        "can_view_shadow": True, "project_access": [{"project_id": w["house"], "access_level": "manager"}]})
    assert r.status_code == 200, r.text
    r = await client.get(f"{API}/accounts/{w['bank']}/reconciliation", headers=h)
    assert r.status_code == 403, r.text
    r = await client.get(f"{API}/accounts/{w['bank']}/reconciliation", headers=w["own"])
    assert r.status_code == 200, r.text


async def test_the_first_transfer_survives_a_code_taken_at_the_same_moment(env, monkeypatch):
    """Someone adds an account between our choosing a code and saving it: take the next one."""
    from app.services import system_accounts

    client, sysdb, _ = env
    w = await world(client)
    real = system_accounts.next_child_code
    taken = []

    def stale(heading, used):
        if not taken:
            taken.append(heading)
            return "1120"  # in use, as if it had just been added
        return real(heading, used)

    monkeypatch.setattr(system_accounts, "next_child_code", stale)
    t = await send(client, w)
    assert taken and t["sent"]["is_transfer"]
    async with sysdb() as s:
        n = (await s.execute(text("SELECT count(*) FROM account WHERE system_key IS NOT NULL AND household_id = (SELECT household_id FROM account WHERE id = CAST(:i AS uuid))"), {"i": w["bank"]})).scalar_one()
    assert n == 2 and D(t["sent"]["lines"][0]["amount"]) > 0
