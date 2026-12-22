"""Category, payee and rule names stay with the projects that use them.

A member who can open only some projects does not see categories, payees, rules or budget lines
that belong only to projects they can't open. Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.integration.helpers import (
    API,
    EDITOR_PERMS,
    TEST_DB_URL,
    auth,
    make_account,
    post_lines,
    signed,
)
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
    # from now on it answers exactly like a payee they made: listed at once, and a second try says it exists
    assert "Dr Mehta" in await _payees(client, w["helper"])
    r = await client.post(f"{API}/payees", json={"name": "Dr Mehta"}, headers=w["helper"])
    assert r.status_code == 409, r.text
    assert (await _spend(client, w, "house", w["groceries"], headers=w["helper"], payee_id=got["id"])).status_code == 201
    # someone else who can't open Personal learns nothing from it until it is used where they can see
    other = await member(client, sysdb, w, {w["house"]: "editor"})
    assert "Dr Mehta" in await _payees(client, other)  # now used in House


async def test_a_visible_duplicate_payee_still_says_it_exists(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    r = await client.post(f"{API}/payees", json={"name": "Shoprite"}, headers=w["helper"])
    assert r.status_code == 409, r.text


# ---- rules ------------------------------------------------------------------------------------


def _rule(payee_op: str, payee: str, category: str) -> dict:
    return {
        "conditions": [{"field": "payee_name", "op": payee_op, "value": payee}],
        "actions": [{"field": "category_account_id", "value": category}],
    }


async def _add_rule(client, headers, body) -> str:
    r = await client.post(f"{API}/rules", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _rule_ids(client, headers) -> set[str]:
    r = await client.get(f"{API}/rules", headers=headers)
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()}


async def test_rules_naming_hidden_things_are_left_out(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    mehta = await _add_rule(client, w["own"], _rule("contains", "Mehta", w["groceries"]))
    medical = await _add_rule(client, w["own"], _rule("is", "Shoprite", w["medical"]))
    shop = await _add_rule(client, w["own"], _rule("is", "Shoprite", w["groceries"]))
    assert await _rule_ids(client, w["helper"]) == {shop}
    assert await _rule_ids(client, w["own"]) >= {mehta, medical, shop}
    for rule in (mehta, medical):
        r = await client.patch(f"{API}/rules/{rule}", json={"is_active": False}, headers=w["helper"])
        assert (r.status_code, r.json()["detail"]) == (404, "rule not found")
        r = await client.delete(f"{API}/rules/{rule}", headers=w["helper"])
        assert (r.status_code, r.json()["detail"]) == (404, "rule not found")


async def test_a_helpers_own_rule_stays_theirs(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    mine = await _add_rule(client, w["helper"], _rule("contains", "Mehta", w["groceries"]))
    assert mine in await _rule_ids(client, w["helper"])


async def test_import_ignores_rules_you_cannot_see(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    await _add_rule(client, w["own"], _rule("contains", "Mehta", w["groceries"]))
    form = {"project_id": w["house"], "source_account_id": w["accra"], "currency": "GHS",
            "date_column": "date", "amount_column": "amount", "payee_column": "payee"}
    csv = b"date,amount,payee\n2026-03-01,-10,Dr Mehta\n"

    async def suggested(headers):
        r = await client.post(f"{API}/transactions/import/preview", data=form,
                              files={"file": ("a.csv", csv, "text/csv")}, headers=headers)
        assert r.status_code == 200, r.text
        return r.json()["rows"][0]["account_id"]

    assert await suggested(w["own"]) == w["groceries"]
    assert await suggested(w["helper"]) is None


# ---- category budgets -------------------------------------------------------------------------


async def _budgeter(client, sysdb, w):
    """An editor on House who may also set envelope budgets."""
    sub = f"b-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=w["org"], org_role="member", permissions=[*EDITOR_PERMS, "budget.manage"]))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' "
            "FROM household_member m JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"),
            {"p": w["house"], "s": sub})
        await s.commit()
    return h


async def test_budget_lines_for_hidden_categories_are_left_out(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    month = {"period": "2026-03"}
    for category in (w["medical"], w["groceries"]):
        r = await client.put(f"{API}/category-budgets/{category}", params=month, json={"allocated": "300"}, headers=w["own"])
        assert r.status_code == 200, r.text
    helper = await _budgeter(client, sysdb, w)
    lines = (await client.get(f"{API}/category-budgets", params=month, headers=helper)).json()
    names = {x["account_name"] for x in lines}
    assert "Groceries" in names and "Medical" not in names
    r = await client.put(f"{API}/category-budgets/{w['medical']}", params=month, json={"allocated": "1"}, headers=helper)
    assert (r.status_code, r.json()["detail"]) == (404, "account not found or is not an expense/income category")
    owner = {x["account_name"] for x in (await client.get(f"{API}/category-budgets", params=month, headers=w["own"])).json()}
    assert {"Medical", "Groceries"} <= owner



# ---- fixes after the whole-branch review --------------------------------------------------------


async def _member_with(client, sysdb, w, extra: list[str]):
    """An editor on House with extra permissions."""
    sub = f"x-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=w["org"], org_role="member", permissions=[*EDITOR_PERMS, *extra]))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' "
            "FROM household_member m JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"),
            {"p": w["house"], "s": sub})
        await s.commit()
    return h


async def test_a_payee_named_by_one_helper_stays_hidden_from_another(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    await _payee(client, w["helper"], "Dr Mehta")
    other = await member(client, sysdb, w, {w["house"]: "editor"})
    assert "Dr Mehta" not in await _payees(client, other)


async def test_a_hidden_payee_id_cannot_be_used(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    r = await _spend(client, w, "house", w["groceries"], headers=w["helper"], payee_id=w["mehta"])
    assert (r.status_code, r.json()["detail"]) == (400, "invalid payee")
    r = await client.post(f"{API}/templates", json={
        "name": "Clinic", "project_id": w["house"], "payee_id": w["mehta"],
        "lines": [{"account_id": w["groceries"], "direction": "debit"}, {"account_id": w["accra"], "direction": "credit"}],
    }, headers=w["helper"])
    assert (r.status_code, r.json()["detail"]) == (400, "invalid payee")


async def test_a_template_cannot_name_a_hidden_category(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await client.post(f"{API}/templates", json={
        "name": "Clinic", "project_id": w["house"],
        "lines": [{"account_id": w["medical"], "direction": "debit"}, {"account_id": w["accra"], "direction": "credit"}],
    }, headers=w["helper"])
    assert (r.status_code, r.json()["detail"]) == (400, HIDDEN_ACCOUNT)
    assert "Medical" not in await _names(client, w["helper"])


async def test_editing_a_rule_makes_it_yours_so_it_cannot_probe_names(env):
    client, sysdb, _ = env
    w = await _with_payees(client, sysdb)
    shop = await _add_rule(client, w["own"], _rule("is", "Shoprite", w["groceries"]))
    r = await client.patch(f"{API}/rules/{shop}", json={"conditions": [{"field": "payee_name", "op": "regex", "value": "^Dr M"}]}, headers=w["helper"])
    assert r.status_code == 200, r.text
    assert shop in await _rule_ids(client, w["helper"])


async def test_automatic_accounts_stay_visible(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await client.post(f"{API}/accounts", json={"name": "Savings", "type": "asset", "opening_balance": "50",
                                                   "opening_project_id": w["personal"]}, headers=w["own"])
    assert r.status_code == 201, r.text
    helper = await _member_with(client, sysdb, w, ["account.manage"])
    assert "Opening Balance" in await _names(client, helper)
    r = await client.post(f"{API}/accounts", json={"name": "House cash", "type": "asset", "opening_balance": "20",
                                                   "opening_project_id": w["house"]}, headers=helper)
    assert r.status_code == 201, r.text


async def test_a_loans_interest_category_counts_as_used_in_its_project(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    car = (await make_account(client, w["own"], "Car loan", "liability"))["id"]
    r = await client.post(f"{API}/loans", json={
        "name": "Car", "project_id": w["house"], "currency": "GHS", "principal": "1000", "annual_rate": "10",
        "tenure_months": 12, "first_due": "2027-06-01", "loan_account_id": car, "interest_account_id": w["medical"],
        "pay_account_id": w["accra"],
    }, headers=w["own"])
    assert r.status_code == 201, r.text
    assert "Medical" in await _names(client, w["helper"])
