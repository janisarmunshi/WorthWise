"""Category, payee and rule names stay with the projects that use them.

A member who can open only some projects does not see categories, payees, rules or budget lines
that belong only to projects they can't open. Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import pytest

from tests.integration.helpers import API, TEST_DB_URL, make_account, post_lines
from tests.integration.test_currency_transfer import member, world

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

CURRENCY = {"personal": "GBP", "house": "GHS"}
HIDDEN_ACCOUNT = (
    "one of these accounts is used only in projects you cannot open; "
    "choose another, or ask the owner to use it in this project first"
)


async def _names(client, headers) -> set[str]:
    r = await client.get(f"{API}/accounts", params={"active_only": False}, headers=headers)
    assert r.status_code == 200, r.text
    return {a["name"] for a in r.json()}


async def _spend(client, w, where: str, category: str, headers=None, **extra):
    bank = w["bank"] if where == "personal" else w["accra"]
    r = await post_lines(
        client, headers or w["own"], w[where], [(category, "debit", "10"), (bank, "credit", "10")],
        currency=CURRENCY[where], **extra,
    )
    return r


async def _setup(client, sysdb):
    w = await world(client)
    w["medical"] = (await make_account(client, w["own"], "Medical", "expense"))["id"]
    w["groceries"] = (await make_account(client, w["own"], "Groceries", "expense"))["id"]
    assert (await _spend(client, w, "personal", w["medical"])).status_code == 201
    assert (await _spend(client, w, "house", w["groceries"])).status_code == 201
    w["helper"] = await member(client, sysdb, w, {w["house"]: "editor"})
    return w


# ---- categories -------------------------------------------------------------------------------


async def test_a_category_used_only_in_a_closed_project_is_hidden(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    seen = await _names(client, w["helper"])
    assert "Groceries" in seen and "Medical" not in seen
    assert {"Medical", "Groceries"} <= await _names(client, w["own"])


async def test_a_category_used_in_an_open_project_too_stays(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    assert (await _spend(client, w, "house", w["medical"])).status_code == 201
    assert "Medical" in await _names(client, w["helper"])


async def test_an_unused_category_stays(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    await make_account(client, w["own"], "Gifts", "expense")
    assert "Gifts" in await _names(client, w["helper"])


async def test_a_category_in_a_template_for_every_project_stays(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await client.post(f"{API}/templates", json={
        "name": "Clinic visit", "project_id": None,
        "lines": [{"account_id": w["medical"], "direction": "debit"}, {"account_id": w["accra"], "direction": "credit"}],
    }, headers=w["own"])
    assert r.status_code == 201, r.text
    assert "Medical" in await _names(client, w["helper"])


async def test_a_helper_cannot_post_to_a_hidden_category(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await _spend(client, w, "house", w["medical"], headers=w["helper"])
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == HIDDEN_ACCOUNT


# ---- payees -----------------------------------------------------------------------------------


async def _payee(client, headers, name: str) -> dict:
    r = await client.post(f"{API}/payees", json={"name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _payees(client, headers) -> set[str]:
    r = await client.get(f"{API}/payees", headers=headers)
    assert r.status_code == 200, r.text
    return {p["name"] for p in r.json()}


async def _with_payees(client, sysdb):
    w = await _setup(client, sysdb)
    w["mehta"] = (await _payee(client, w["own"], "Dr Mehta"))["id"]
    w["shoprite"] = (await _payee(client, w["own"], "Shoprite"))["id"]
    await _payee(client, w["own"], "Tailor")
    assert (await _spend(client, w, "personal", w["medical"], payee_id=w["mehta"])).status_code == 201
    assert (await _spend(client, w, "house", w["groceries"], payee_id=w["shoprite"])).status_code == 201
    return w


async def test_a_payee_used_only_in_a_closed_project_is_hidden(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    seen = await _payees(client, w["helper"])
    assert "Shoprite" in seen and "Tailor" in seen and "Dr Mehta" not in seen
    assert {"Dr Mehta", "Shoprite", "Tailor"} <= await _payees(client, w["own"])


async def test_naming_a_hidden_payee_reuses_it_quietly(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    got = await _payee(client, w["helper"], "Dr Mehta")
    assert got["id"] == w["mehta"]
    assert (await _spend(client, w, "house", w["groceries"], headers=w["helper"], payee_id=got["id"])).status_code == 201
    assert "Dr Mehta" in await _payees(client, w["helper"])


async def test_a_visible_duplicate_payee_still_says_it_exists(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    r = await client.post(f"{API}/payees", json={"name": "Shoprite"}, headers=w["helper"])
    assert r.status_code == 409, r.text
