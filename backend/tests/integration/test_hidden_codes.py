"""Account codes stay with people who can open every project.

Codes are numbered in order across the whole household, so a gap in the numbers a limited member
can see tells them an account exists that they can't open. People who can open only some projects
see no codes at all, and the accounts they add get a code chosen for them. Opt-in via
``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import re
import uuid

import pytest
from sqlalchemy import text

from tests.integration.helpers import API, EDITOR_PERMS, TEST_DB_URL, auth, make_account, signed
from tests.integration.test_currency_transfer import send, world
from tests.integration.test_hidden_names import _budgeter

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

# a chart code: digits, optionally dotted (1100, 1100.01)
CODE = re.compile(r"\b\d{4}(\.\d+)?\b")
YEAR = {"date_from": "2026-01-01", "date_to": "2026-12-31"}


async def _editor(client, sysdb, w):
    """An editor on House only, who may add accounts (as the editor role can)."""
    sub = f"c-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=w["org"], org_role="member", permissions=[*EDITOR_PERMS, "account.manage"]))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' "
            "FROM household_member m JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"),
            {"p": w["house"], "s": sub})
        await s.commit()
    return h


async def _setup(client, sysdb):
    w = await world(client)
    await send(client, w)
    w["helper"] = await _editor(client, sysdb, w)
    return w


async def _accounts(client, headers):
    r = await client.get(f"{API}/accounts", params={"active_only": False}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_limited_member_sees_no_codes_in_the_chart(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    seen = await _accounts(client, w["helper"])
    assert seen, "the helper still sees the accounts they can use"
    assert {a["code"] for a in seen} == {""}
    assert all(a["code"] for a in await _accounts(client, w["own"]))


async def test_the_ledger_hides_the_code_and_the_file_name_leaves_it_out(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await client.get(f"{API}/accounts/{w['accra']}/ledger", headers=w["helper"])
    assert r.status_code == 200, r.text
    assert r.json()["account"]["code"] == ""
    r = await client.get(f"{API}/accounts/{w['accra']}/ledger", params={"format": "csv"}, headers=w["helper"])
    assert r.status_code == 200, r.text
    assert not CODE.search(r.headers["content-disposition"])
    own = await client.get(f"{API}/accounts/{w['accra']}/ledger", params={"format": "csv"}, headers=w["own"])
    assert CODE.search(own.headers["content-disposition"])


async def test_a_limited_member_cannot_choose_or_preview_a_code(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await client.post(f"{API}/accounts", json={"name": "Taxi", "type": "expense", "code": "6999"}, headers=w["helper"])
    assert r.status_code == 403, r.text
    assert "choose an account code" in r.json()["detail"]
    r = await client.get(f"{API}/accounts/next-code", params={"type": "expense"}, headers=w["helper"])
    assert r.status_code == 200, r.text
    assert r.json() == {"code": ""}


async def test_a_limited_members_new_account_gets_a_code_they_do_not_see(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    made = await make_account(client, w["helper"], "Taxi", "expense")
    assert made["code"] == ""
    owner = {a["id"]: a["code"] for a in await _accounts(client, w["own"])}
    assert CODE.fullmatch(owner[made["id"]])


async def test_owners_can_still_choose_a_code(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    made = await make_account(client, w["own"], "Taxi", "expense", code="6999")
    assert made["code"] == "6999"


def _labels(node) -> list[str]:
    """Every "label" and "code" value anywhere in a report."""
    if isinstance(node, dict):
        found = [str(v) for k, v in node.items() if k in ("label", "code") and v is not None]
        return found + [x for v in node.values() for x in _labels(v)]
    if isinstance(node, list):
        return [x for v in node for x in _labels(v)]
    return []


async def test_reports_show_no_codes_to_a_limited_member(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    params = {**YEAR, "currency_view": "other", "currency": "GHS", "show_zero": True}
    for name in ("profit-loss", "analysis"):
        r = await client.get(f"{API}/reports/{name}", headers=w["helper"], params=params)
        assert r.status_code == 200, f"{name}: {r.text}"
        labels = _labels(r.json())
        assert labels, name
        assert not any(CODE.search(x) for x in labels), (name, labels)
    # the balance reports are refused outright to people who can't open every project
    for name in ("trial-balance", "balance-sheet", "cash-flow-statement", "revaluation"):
        r = await client.get(f"{API}/reports/{name}", headers=w["helper"], params=params)
        assert r.status_code == 403, f"{name}: {r.text}"
    tb = await client.get(f"{API}/reports/trial-balance", headers=w["own"], params={**YEAR, "show_zero": True})
    assert any(CODE.match(row["label"]) for row in tb.json()["rows"])


async def test_budget_lines_show_no_codes_to_a_limited_member(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    groceries = await make_account(client, w["own"], "Groceries", "expense")
    month = {"period": "2026-06"}
    r = await client.put(f"{API}/category-budgets/{groceries['id']}", params=month, json={"allocated": "300"}, headers=w["own"])
    assert r.status_code == 200, r.text
    helper = await _budgeter(client, sysdb, w)
    mine = (await client.get(f"{API}/category-budgets", params=month, headers=helper)).json()
    assert mine and {x["account_code"] for x in mine} == {""}
    owner = (await client.get(f"{API}/category-budgets", params=month, headers=w["own"])).json()
    assert all(x["account_code"] for x in owner)


async def test_posting_to_a_heading_names_it_without_its_code(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    heading = next(a for a in await _accounts(client, w["own"]) if a["code"] == "1000")
    r = await client.post(f"{API}/transactions", headers=w["helper"], json={
        "date": "2026-06-01", "project_id": w["house"], "currency": "GHS", "description": "x",
        "lines": [{"account_id": heading["id"], "direction": "debit", "amount": "1"},
                  {"account_id": w["accra"], "direction": "credit", "amount": "1"}]})
    assert r.status_code in (400, 422), r.text
    assert "1000" not in r.text


@pytest.mark.parametrize(("under", "heading"), [("loans", "2200"), ("loan_interest", "5700")])
async def test_a_new_loan_account_goes_under_its_heading_without_codes(env, under, heading):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    made = await make_account(client, w["helper"], "Car loan", under=under)
    owner = {a["id"]: a for a in await _accounts(client, w["own"])}
    assert owner[made["parent_account_id"]]["code"] == heading


async def test_under_and_a_parent_cannot_both_be_given(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    r = await client.post(f"{API}/accounts", headers=w["own"], json={"name": "x", "under": "loans", "parent_account_id": w["bank"]})
    assert r.status_code == 422, r.text


async def test_a_currency_mismatch_names_the_account_without_its_code(env):
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    groceries = await make_account(client, w["own"], "Groceries", "expense")
    r = await client.post(f"{API}/transactions", headers=w["helper"], json={
        "date": "2026-06-01", "project_id": w["house"], "currency": "GBP", "description": "x",
        "lines": [{"account_id": groceries["id"], "direction": "debit", "amount": "1"},
                  {"account_id": w["accra"], "direction": "credit", "amount": "1"}]})
    assert r.status_code == 422, r.text
    assert "House account" in r.text and not CODE.search(r.json()["detail"])


async def test_a_limited_members_chart_is_in_name_order(env):
    """Code order would give hidden accounts away (a full heading moves on to suffix codes)."""
    client, sysdb, _ = env
    w = await _setup(client, sysdb)
    await make_account(client, w["own"], "Zebra crossing fees", "expense")
    await make_account(client, w["own"], "Apples", "expense")
    names = [a["name"] for a in await _accounts(client, w["helper"])]
    assert names == sorted(names, key=str.casefold)
    owner = [a["code"] for a in await _accounts(client, w["own"])]
    assert owner == sorted(owner)


async def test_apply_template_needs_every_project(env):
    client, sysdb, _ = env
    w = await world(client)
    from tests.integration.helpers import auth, signed  # noqa: PLC0415
    sub = f"t-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=w["org"], org_role="member", permissions=[*EDITOR_PERMS, "project.manage"]))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    r = await client.post(f"{API}/accounts/apply-template", json={"template": "family"}, headers=h)
    assert r.status_code == 403, r.text
