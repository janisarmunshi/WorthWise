"""Balances honour per-member visibility; headings roll up their descendants."""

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
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=own)).json()["id"]
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=own)).json()["id"]
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    return own, ed, a, b


async def _accounts(client, headers, own=None):
    """Accounts by code. Pass the owner's ``own`` headers for someone who sees no codes."""
    r = await client.get(f"{API}/accounts", headers=headers)
    assert r.status_code == 200, r.text
    if own is None:
        return {a["code"]: a for a in r.json()}
    codes = {a["id"]: a["code"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    return {codes[a["id"]]: a for a in r.json()}


def _txn(project, debit_id, credit_id, amount, *, primary=None):
    line = {"amount": amount}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
    return {
        "project_id": project,
        "date": "2026-10-01",
        "currency": "INR",
        "status": "posted",
        "lines": [
            {"account_id": debit_id, "direction": "debit", **line},
            {"account_id": credit_id, "direction": "credit", **line},
        ],
    }


async def _post(client, headers, body):
    r = await client.post(f"{API}/transactions", json=body, headers=headers)
    assert r.status_code == 201, r.text


async def test_restricted_member_balance_uses_primary_only(env):
    client, _, _ = env
    own, ed, a, _b = await _setup(client)
    acc = await _accounts(client, own)
    food, cash = acc["5300"], acc["1120"]
    await _post(client, own, _txn(a, food["id"], cash["id"], "1234.56", primary="600"))
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": a, "access_level": "viewer"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text

    owner_food = (await _accounts(client, own))["5300"]
    assert float(owner_food["current_balance"]) == 1234.56

    ed_food = (await _accounts(client, ed, own))["5300"]
    assert float(ed_food["current_balance"]) == 600
    assert "1234.56" not in str(ed_food.values())

    # Shadow access granted: the editor now sees the full amount.
    r = await client.patch(f"{API}/members/ed/access", json={"can_view_shadow": True}, headers=own)
    assert r.status_code == 200, r.text
    assert float((await _accounts(client, ed, own))["5300"]["current_balance"]) == 1234.56


async def test_project_limited_member_sees_only_their_projects(env):
    client, _, _ = env
    own, ed, a, b = await _setup(client)
    acc = await _accounts(client, own)
    food, cash = acc["5300"], acc["1120"]
    await _post(client, own, _txn(a, food["id"], cash["id"], "100"))
    await _post(client, own, _txn(b, food["id"], cash["id"], "70"))
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"can_view_shadow": True, "project_access": [{"project_id": a, "access_level": "viewer"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    assert float((await _accounts(client, ed, own))["5300"]["current_balance"]) == 100
    assert float((await _accounts(client, own))["5300"]["current_balance"]) == 170


async def test_heading_balance_rolls_up(env):
    client, _, _ = env
    own, _ed, a, _b = await _setup(client)
    acc = await _accounts(client, own)
    cash = acc["1120"]
    await _post(client, own, _txn(a, acc["5300"]["id"], cash["id"], "100"))
    await _post(client, own, _txn(a, acc["5400"]["id"], cash["id"], "50"))
    acc = await _accounts(client, own)
    assert float(acc["5300"]["current_balance"]) == 100
    assert float(acc["5400"]["current_balance"]) == 50
    assert float(acc["5000"]["current_balance"]) == 150
