"""The project plan API: reading a month, editing figures, using the suggestion, spending limits."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from app.services.plan import period_of, shift_period
from tests.integration.helpers import API, TEST_DB_URL, auth, book, dev, make_org, post_txn, set_org_currency, signed, without_ids

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

NOW = period_of(date.today())
LAST = shift_period(NOW, -1)
NEXT = shift_period(NOW, 1)


def day(period: str, d: int = 5) -> str:
    return f"{period}-{d:02d}"


async def _plan(client, headers, project, period=NOW):
    r = await client.get(f"{API}/plans/{project}", params={"period": period}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _row(plan, account):
    return next(r for r in plan["rows"] if r["account_id"] == account)


async def test_read_current_month_saves_and_shows_actuals(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    await post_txn(client, own, b, "300", day=day(LAST))
    await post_txn(client, own, b, "1500", day=day(NOW, 1), debit=b["cash"], credit=b["income"])
    await post_txn(client, own, b, "400", day=day(NOW, 1))
    plan = await _plan(client, own, b["project"])
    assert plan["state"] == "saved" and plan["currency"] == "USD"
    food = _row(plan, b["expense"])
    assert food["kind"] == "expense" and food["source"] == "average" and food["edited"] is False
    assert float(food["actual"]) == 400 and float(food["projected"]) == float(food["original"])
    assert float(food["difference"]) == float(food["projected"]) - 400  # spending: projected - actual
    pay = _row(plan, b["income"])
    assert float(pay["actual"]) == 1500 and float(pay["difference"]) == 1500  # income: actual - projected (none)
    assert plan["planning_since"] == NOW


async def test_edit_keeps_original_and_carries_forward(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    await post_txn(client, own, b, "300", day=day(LAST))
    before = _row(await _plan(client, own, b["project"]), b["expense"])
    r = await client.put(f"{API}/plans/{b['project']}/lines/{b['expense']}",
                         json={"period": NOW, "amount": "2600"}, headers=own)
    assert r.status_code == 200, r.text
    food = _row(r.json(), b["expense"])
    assert float(food["projected"]) == 2600 and food["original"] == before["original"]
    assert food["edited"] is True and food["source"] == "yours"
    nxt = _row(await _plan(client, own, b["project"], NEXT), b["expense"])
    assert float(nxt["projected"]) == 2600 and nxt["source"] == "yours" and nxt["original"] is None
    # "this month only" leaves later months alone
    await client.put(f"{API}/plans/{b['project']}/lines/{b['income']}",
                     json={"period": NOW, "amount": "900", "this_month_only": True}, headers=own)
    assert float(_row(await _plan(client, own, b["project"]), b["income"])["projected"]) == 900
    assert not any(r["account_id"] == b["income"] for r in (await _plan(client, own, b["project"], NEXT))["rows"])


async def test_use_suggestion(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    await post_txn(client, own, b, "300", day=day(LAST))
    url = f"{API}/plans/{b['project']}/lines/{b['expense']}"
    await client.put(url, json={"period": NOW, "amount": "2600"}, headers=own)
    r = await client.delete(url, params={"period": NOW}, headers=own)
    assert r.status_code == 200, r.text
    food = _row(r.json(), b["expense"])
    assert food["projected"] == food["original"] and food["edited"] is False and food["source"] == "average"
    assert _row(await _plan(client, own, b["project"], NEXT), b["expense"])["source"] == "average"


async def test_original_is_frozen(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    await post_txn(client, own, b, "300", day=day(LAST))
    original = _row(await _plan(client, own, b["project"]), b["expense"])["original"]
    await post_txn(client, own, b, "900", day=day(LAST, 9))  # the average moves
    body = {"name": "Rent", "project_id": b["project"], "currency": "USD", "frequency": "monthly",
            "start_date": day(NOW, 1), "lines": [{"account_id": b["expense"], "direction": "debit", "amount": "50"},
                                               {"account_id": b["cash"], "direction": "credit", "amount": "50"}]}
    await client.post(f"{API}/recurring", json=body, headers=own)
    url = f"{API}/plans/{b['project']}/lines/{b['expense']}"
    await client.put(url, json={"period": NOW, "amount": "2600"}, headers=own)
    await client.delete(url, params={"period": NOW}, headers=own)
    food = _row(await _plan(client, own, b["project"]), b["expense"])
    assert food["original"] == original
    assert food["source"] == "recurring"  # the fresh suggestion now comes from the schedule


async def test_edit_rules(env):
    client, _, _ = env
    own, org = await make_org(client)
    b = await book(client, own)
    url = f"{API}/plans/{b['project']}/lines/{b['expense']}"
    r = await client.put(url, json={"period": LAST, "amount": "10"}, headers=own)
    assert r.status_code == 409 and r.json()["detail"] == "This month has ended; its plan is read only"
    editor = auth(dev("ed", org, "editor"))
    assert (await client.get(f"{API}/me", headers=editor)).status_code == 200
    assert (await client.put(url, json={"period": NOW, "amount": "10"}, headers=editor)).status_code == 403
    viewer = auth(dev("vi", org, "viewer"))
    assert (await client.get(f"{API}/me", headers=viewer)).status_code == 200
    r = await client.patch(f"{API}/members/vi/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "viewer"}]}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/plans/{b['project']}", params={"period": NOW}, headers=viewer)).status_code == 200
    other = await book(client, own, "Other")
    outsider = auth(dev("vo", org, "viewer"))
    assert (await client.get(f"{API}/me", headers=outsider)).status_code == 200
    r = await client.patch(f"{API}/members/vo/access",
                           json={"project_access": [{"project_id": other["project"], "access_level": "viewer"}]}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/plans/{b['project']}", params={"period": NOW}, headers=outsider)).status_code == 403
    assert (await client.get(f"{API}/plans/{b['project']}", params={"period": "2027-13"}, headers=own)).status_code == 422


async def test_hidden_amounts_not_in_projection_or_restricted_actual(env):
    client, _, _ = env
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=own)).status_code == 200
    await set_org_currency(client, own, "USD")
    b = await book(client, own)
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200

    def split(amount, primary, on):
        line = {"amount": amount, "split_mode": "absolute", "split_primary": primary}
        return {"project_id": b["project"], "date": on, "currency": "USD", "status": "posted", "lines": [
            {"account_id": b["expense"], "direction": "debit", **line},
            {"account_id": b["cash"], "direction": "credit", **line}]}

    for body in (split("1000", "100", day(LAST)), split("500", "200", day(NOW, 1))):
        r = await client.post(f"{API}/transactions", json=body, headers=own)
        assert r.status_code == 201, r.text
    owner_row = _row(await _plan(client, own, b["project"]), b["expense"])
    assert float(owner_row["original"]) == 100  # one month of books; the hidden 900 is left out
    assert float(owner_row["actual"]) == 500
    r = await client.patch(f"{API}/members/ed/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "viewer"}]}, headers=own)
    assert r.status_code == 200, r.text
    ed_plan = await _plan(client, ed, b["project"])
    assert float(_row(ed_plan, b["expense"])["actual"]) == 200
    assert float(ed_plan["totals"]["spending"]["actual"]) == 200
    assert "500" not in without_ids(ed_plan)


async def test_budget_patch_delete_and_carry(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    r = await client.post(f"{API}/budgets", json={"name": "Home", "project_id": b["project"], "period": NOW,
                                                 "limit_amount": "7000"}, headers=own)
    assert r.status_code == 201, r.text
    bid = r.json()["id"]
    r = await client.patch(f"{API}/budgets/{bid}", json={"limit_amount": "6500", "carry_forward": True}, headers=own)
    assert r.status_code == 200, r.text
    assert float(r.json()["limit_amount"]) == 6500 and r.json()["carry_forward"] is True
    limit = (await _plan(client, own, b["project"]))["limit"]
    assert limit["budget_id"] == bid and float(limit["amount"]) == 6500 and limit["carry_forward"] is True
    assert (await client.delete(f"{API}/budgets/{bid}", headers=own)).status_code == 204
    assert (await _plan(client, own, b["project"]))["limit"] is None


async def test_use_suggestion_later_keeps_months_in_between(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    url = f"{API}/plans/{b['project']}/lines/{b['expense']}"
    later = shift_period(NOW, 3)
    await client.put(url, json={"period": NEXT, "amount": "2600"}, headers=own)
    r = await client.delete(url, params={"period": later}, headers=own)
    assert r.status_code == 200, r.text
    for month in (NEXT, shift_period(NOW, 2)):
        row = _row(await _plan(client, own, b["project"], month), b["expense"])
        assert float(row["projected"]) == 2600 and row["source"] == "yours"
    assert not any(r["account_id"] == b["expense"] for r in (await _plan(client, own, b["project"], later))["rows"])


async def test_organization_limits_need_every_project(env):
    client, _, _ = env
    own, org = await make_org(client)
    b = await book(client, own)
    limit = {"project_id": None, "name": "Spending limit", "period": NOW, "limit_amount": "5000"}
    org_limit = (await client.post(f"{API}/budgets", json=limit, headers=own)).json()["id"]
    # an editor of one project who may manage budgets
    sub = f"bm-{uuid.uuid4().hex[:6]}"
    bm = auth(signed(sub, org_id=org, org_role="editor", permissions=["transaction.create", "report.view", "budget.manage"]))
    assert (await client.get(f"{API}/me", headers=bm)).status_code == 200
    r = await client.patch(f"{API}/members/{sub}/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "editor"}]}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.post(f"{API}/budgets", json=limit, headers=bm)).status_code == 403
    assert (await client.patch(f"{API}/budgets/{org_limit}", json={"limit_amount": "1"}, headers=bm)).status_code in (403, 404)
    assert (await client.delete(f"{API}/budgets/{org_limit}", headers=bm)).status_code in (403, 404)
    assert org_limit not in {x["id"] for x in (await client.get(f"{API}/budgets", headers=bm)).json()}
    # their own project's limit is fine
    mine = await client.post(f"{API}/budgets", json={**limit, "project_id": b["project"]}, headers=bm)
    assert mine.status_code == 201, mine.text
