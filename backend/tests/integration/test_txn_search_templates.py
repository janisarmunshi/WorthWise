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


async def test_template_amounts_are_plain_like_the_entries_they_fill(env):
    """A template can't hold a split, so every member who uses it reads, stores and changes its
    amounts, on a project or household-wide."""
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
    p2 = (await client.post(f"{API}/projects", json={"name": "P2"}, headers=own)).json()["id"]
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": p2, "access_level": "editor"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    bound = (await client.post(
        f"{API}/templates", json={"name": "B", "project_id": project, "lines": lines}, headers=own
    )).json()

    theirs = {t["name"]: t for t in (await client.get(f"{API}/templates", headers=ed)).json()}
    assert [float(ln["amount"]) for ln in theirs["B"]["lines"]] == [1234.56, 1234.56]
    for body in (
        {"name": "X", "project_id": project, "lines": lines},
        {"name": "Y", "lines": lines},
    ):
        r = await client.post(f"{API}/templates", json=body, headers=ed)
        assert r.status_code == 201, r.text
        assert float(r.json()["lines"][0]["amount"]) == 1234.56
    url = f"{API}/templates/{bound['id']}"
    relined = [ln | {"amount": "99"} for ln in lines]
    r = await client.patch(url, json={"lines": relined}, headers=ed)
    assert r.status_code == 200, r.text
    assert [float(ln["amount"]) for ln in r.json()["lines"]] == [99, 99]
    r = await client.patch(url, json={"project_id": p2}, headers=ed)
    assert r.status_code == 200 and r.json()["project_id"] == p2, r.text
