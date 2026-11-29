"""Transaction search/paging filters and reusable entry templates."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

EDITOR_PERMS = ["transaction.create", "instrument.manage", "report.view", "transaction.view_shadow"]


async def _setup(client):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=EDITOR_PERMS))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    accounts = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    return own, ed, project, accounts


def _body(project, acc, desc, amount="100", day="2026-03-01", expense="5300", status="posted",
          primary=None, **extra):
    line = {"amount": amount}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
    return {
        "project_id": project, "date": day, "currency": "INR", "status": status,
        "description": desc,
        "lines": [
            {"account_id": acc[expense]["id"], "direction": "debit", **line},
            {"account_id": acc["1110"]["id"], "direction": "credit", **line},
        ],
    } | extra


async def _post(client, headers, body):
    r = await client.post(f"{API}/transactions", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _three(client, own, project, acc):
    await _post(client, own, _body(project, acc, "Maid salary", "100", "2026-03-01", "5300"))
    await _post(client, own, _body(project, acc, "100%_fun", "200", "2026-03-02", "5400"))
    t3 = await _post(client, own, _body(project, acc, "Groceries", "300", "2026-03-03", "5300",
                                        notes="weekly"))
    r = await client.post(f"{API}/transactions/{t3['id']}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 200, r.text


async def test_search_and_filters(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    await _three(client, own, project, acc)

    async def names(**p):
        r = await client.get(f"{API}/transactions", params=p, headers=own)
        assert r.status_code == 200, r.text
        return [t["description"] for t in r.json()]

    assert await names(q="MAID") == ["Maid salary"]
    assert await names(q="weekly") == ["Groceries"]
    assert await names(q="%") == ["100%_fun"]  # wildcards are literal
    assert await names(q="_") == ["100%_fun"]
    heading = acc["5000"]["id"]
    assert set(await names(account_id=heading)) == {"Maid salary", "100%_fun", "Groceries"}
    assert await names(account_id=acc["5400"]["id"]) == ["100%_fun"]
    assert await names(status="void") == ["Groceries"]
    assert await names(date_from="2026-03-02", date_to="2026-03-02") == ["100%_fun"]
    assert await names(amount_min="150", amount_max="250") == ["100%_fun"]


async def test_search_matches_payee_name(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    payee = (await client.post(f"{API}/payees", json={"name": "Acme Traders"}, headers=own)).json()
    await _post(client, own, _body(project, acc, "one", payee_id=payee["id"]))
    await _post(client, own, _body(project, acc, "two", counterparty="Zed Corp"))
    r = await client.get(f"{API}/transactions", params={"q": "acme"}, headers=own)
    assert [t["description"] for t in r.json()] == ["one"]
    r = await client.get(f"{API}/transactions", params={"q": "zed"}, headers=own)
    assert [t["description"] for t in r.json()] == ["two"]


async def test_paging_header(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    await _three(client, own, project, acc)
    r = await client.get(f"{API}/transactions", params={"limit": 2}, headers=own)
    assert len(r.json()) == 2 and r.headers["X-Total-Count"] == "3"
    assert r.json()[0]["description"] == "Groceries"  # newest first
    r = await client.get(f"{API}/transactions", params={"limit": 2, "offset": 2}, headers=own)
    assert len(r.json()) == 1 and r.headers["X-Total-Count"] == "3"
    r = await client.get(f"{API}/transactions", headers=own)
    assert len(r.json()) == 3 and r.headers["X-Total-Count"] == "3"


async def test_templates_crud_and_heading_guard(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    payee = (await client.post(f"{API}/payees", json={"name": "P1"}, headers=own)).json()
    lines = [
        {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "50", "memo": "m"},
        {"account_id": acc["1110"]["id"], "direction": "credit"},
    ]
    r = await client.post(
        f"{API}/templates",
        json={"name": "Rent", "project_id": project, "payee_id": payee["id"], "lines": lines},
        headers=own,
    )
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert float(r.json()["lines"][0]["amount"]) == 50
    assert len((await client.get(f"{API}/templates", headers=own)).json()) == 1
    r = await client.patch(f"{API}/templates/{tid}", json={"name": "Rent2"}, headers=own)
    assert r.status_code == 200 and r.json()["name"] == "Rent2"

    bad = [{"account_id": acc["5000"]["id"], "direction": "debit"}]
    r = await client.post(f"{API}/templates", json={"name": "H", "lines": bad}, headers=own)
    assert r.status_code == 400
    r = await client.patch(f"{API}/templates/{tid}", json={"lines": bad}, headers=own)
    assert r.status_code == 400
    shadow = [{"account_id": acc["5300"]["id"], "direction": "debit", "split_primary": "1"}]
    r = await client.post(f"{API}/templates", json={"name": "S", "lines": shadow}, headers=own)
    assert r.status_code == 422
    neg = [{"account_id": acc["5300"]["id"], "direction": "debit", "amount": "-1"}]
    r = await client.post(f"{API}/templates", json={"name": "N", "lines": neg}, headers=own)
    assert r.status_code == 422
    r = await client.post(
        f"{API}/templates",
        json={"name": "X", "payee_id": str(uuid.uuid4()), "lines": lines},
        headers=own,
    )
    assert r.status_code == 400

    assert (await client.delete(f"{API}/templates/{tid}", headers=own)).status_code == 204
    assert (await client.get(f"{API}/templates", headers=own)).json() == []
    assert (await client.delete(f"{API}/templates/{tid}", headers=own)).status_code == 404


async def test_amount_filter_uses_visible_amount(env):
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    await _post(client, own, _body(project, acc, "split", "1234.56", primary="600"))
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": project, "access_level": "viewer"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    p = {"amount_min": "1000"}
    assert len((await client.get(f"{API}/transactions", params=p, headers=ed)).json()) == 0
    assert len((await client.get(f"{API}/transactions", params=p, headers=own)).json()) == 1
    p = {"amount_max": "700"}
    assert len((await client.get(f"{API}/transactions", params=p, headers=ed)).json()) == 1
    assert len((await client.get(f"{API}/transactions", params=p, headers=own)).json()) == 0


async def test_template_amounts_hidden_from_restricted_members(env):
    """A restricted member never stores or reads a template amount (it could be a split's full
    amount); full-amount callers keep them."""
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": project, "access_level": "editor"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    lines = [
        {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "1234.56"},
        {"account_id": acc["1110"]["id"], "direction": "credit", "amount": "1234.56"},
    ]
    no_amounts = [{k: v for k, v in ln.items() if k != "amount"} for ln in lines]
    bound = (await client.post(
        f"{API}/templates", json={"name": "B", "project_id": project, "lines": lines}, headers=own
    )).json()
    r = await client.post(f"{API}/templates", json={"name": "F", "lines": lines}, headers=own)
    assert r.status_code == 201, r.text
    assert float(bound["lines"][0]["amount"]) == 1234.56

    # owner still reads amounts; the restricted member reads none (list strips them)
    mine = {t["name"]: t for t in (await client.get(f"{API}/templates", headers=own)).json()}
    assert float(mine["B"]["lines"][0]["amount"]) == 1234.56
    assert float(mine["F"]["lines"][1]["amount"]) == 1234.56
    theirs = {t["name"]: t for t in (await client.get(f"{API}/templates", headers=ed)).json()}
    assert set(theirs) == {"B", "F"}
    for t in theirs.values():
        assert all(ln["amount"] is None for ln in t["lines"]), t

    # the restricted member can't store amounts (create or patch), on a project or household-wide
    msg = "templates can store amounts only for projects where you see full amounts"
    for body in (
        {"name": "X", "project_id": project, "lines": lines},
        {"name": "Y", "lines": lines},
    ):
        r = await client.post(f"{API}/templates", json=body, headers=ed)
        assert r.status_code == 422 and r.json()["detail"] == msg, r.text
    # (a lines PATCH on a template with stored amounts they can't see is 409, see below)
    # ...but may save templates without amounts, and PATCH responses strip amounts too
    r = await client.post(
        f"{API}/templates", json={"name": "Z", "project_id": project, "lines": no_amounts},
        headers=ed,
    )
    assert r.status_code == 201, r.text
    r = await client.patch(f"{API}/templates/{bound['id']}", json={"name": "B2"}, headers=ed)
    assert r.status_code == 200 and all(ln["amount"] is None for ln in r.json()["lines"]), r.text
    # renaming didn't drop the stored amounts
    mine = {t["name"]: t for t in (await client.get(f"{API}/templates", headers=own)).json()}
    assert float(mine["B2"]["lines"][0]["amount"]) == 1234.56


async def test_template_with_hidden_amounts_cannot_be_moved_or_relined(env):
    """R15: a caller without full amounts on a template's current scope can't move its stored
    amounts elsewhere (e.g. to a project where they do see full amounts) nor replace its lines."""
    client, _, _ = env
    own, ed, p1, acc = await _setup(client)
    p2 = (await client.post(f"{API}/projects", json={"name": "P2"}, headers=own)).json()["id"]
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [
            {"project_id": p1, "access_level": "editor"},
            {"project_id": p2, "access_level": "editor", "can_view_shadow": True},
        ]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    lines = [
        {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "1234.56"},
        {"account_id": acc["1110"]["id"], "direction": "credit", "amount": "1234.56"},
    ]
    no_amounts = [{k: v for k, v in ln.items() if k != "amount"} for ln in lines]
    on_p1 = (await client.post(
        f"{API}/templates", json={"name": "A", "project_id": p1, "lines": lines}, headers=own
    )).json()
    wide = (await client.post(
        f"{API}/templates", json={"name": "W", "lines": lines}, headers=own
    )).json()
    msg = "this template has amounts you can't see; ask someone with full access to change it"
    for tpl in (on_p1, wide):
        url = f"{API}/templates/{tpl['id']}"
        r = await client.patch(url, json={"project_id": p2}, headers=ed)
        assert r.status_code == 409 and r.json()["detail"] == msg, r.text
        r = await client.patch(url, json={"lines": no_amounts}, headers=ed)
        assert r.status_code == 409 and r.json()["detail"] == msg, r.text
        rename = {"name": tpl["name"] + "2", "description": "d"}
        r = await client.patch(url, json=rename, headers=ed)
        assert r.status_code == 200, r.text
        assert all(ln["amount"] is None for ln in r.json()["lines"])
    mine = {t["name"]: t for t in (await client.get(f"{API}/templates", headers=own)).json()}
    assert mine["A2"]["project_id"] == p1 and mine["W2"]["project_id"] is None
    for name in ("A2", "W2"):
        assert [float(ln["amount"]) for ln in mine[name]["lines"]] == [1234.56, 1234.56]
    # never shown on P2 either
    theirs = {t["name"]: t for t in (await client.get(f"{API}/templates", headers=ed)).json()}
    assert all(ln["amount"] is None for t in theirs.values() for ln in t["lines"])
    # the owner may still move it
    r = await client.patch(f"{API}/templates/{on_p1['id']}", json={"project_id": p2}, headers=own)
    assert r.status_code == 200, r.text
