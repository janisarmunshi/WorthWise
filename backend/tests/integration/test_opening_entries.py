"""Opening balances are posted entries against 3100 Opening Balance, not a number on the account."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def _setup(client, *, with_project=True):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    project = None
    if with_project:
        project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()[
            "id"
        ]
    accounts = (await client.get(f"{API}/accounts", headers=own)).json()
    return own, project, {a["code"]: a for a in accounts}


async def _openings(client, headers, *, status="posted"):
    txns = (await client.get(f"{API}/transactions", headers=headers)).json()
    return [t for t in txns if t["is_opening"] and t["status"] == status]


async def _account(client, headers, account_id):
    accounts = (await client.get(f"{API}/accounts", headers=headers)).json()
    return next(a for a in accounts if a["id"] == account_id)


def _sides(txn):
    return {(ln["account_id"], ln["direction"], float(ln["amount"])) for ln in txn["lines"]}


async def test_create_with_opening_balance_creates_entry(env):
    client, _, _ = env
    own, project, acc = await _setup(client)
    r = await client.post(
        f"{API}/accounts",
        json={"name": "Wallet", "parent_account_id": acc["1100"]["id"], "opening_balance": "500"},
        headers=own,
    )
    assert r.status_code == 201, r.text
    child = r.json()
    assert float(child["current_balance"]) == 500
    assert float(child["opening_balance"]) == 500

    listed = await _account(client, own, child["id"])
    assert float(listed["current_balance"]) == 500
    assert float(listed["opening_balance"]) == 500

    openings = await _openings(client, own)
    assert len(openings) == 1
    txn = openings[0]
    assert txn["description"] == "Opening balance"
    assert txn["project_id"] == project
    assert _sides(txn) == {
        (child["id"], "debit", 500.0),
        (acc["3100"]["id"], "credit", 500.0),
    }
    # The equity account carries the offset, and the column itself is never used.
    assert float((await _account(client, own, acc["3100"]["id"]))["current_balance"]) == 500
    assert float((await _account(client, own, acc["3100"]["id"]))["opening_balance"]) == 0


async def test_credit_normal_opening(env):
    client, _, _ = env
    own, _, acc = await _setup(client)
    r = await client.post(
        f"{API}/accounts",
        json={"name": "Visa", "parent_account_id": acc["2100"]["id"], "opening_balance": "2000"},
        headers=own,
    )
    assert r.status_code == 201, r.text
    card = r.json()
    assert float(card["current_balance"]) == 2000
    (txn,) = await _openings(client, own)
    assert _sides(txn) == {
        (card["id"], "credit", 2000.0),
        (acc["3100"]["id"], "debit", 2000.0),
    }
    assert float((await _account(client, own, card["id"]))["current_balance"]) == 2000


async def test_edit_opening_balance_replaces_entry(env):
    client, _, _ = env
    own, _, acc = await _setup(client)
    child = (
        await client.post(
            f"{API}/accounts",
            json={
                "name": "Wallet",
                "parent_account_id": acc["1100"]["id"],
                "opening_balance": "500",
                "opening_as_of": "2026-02-01",
            },
            headers=own,
        )
    ).json()
    (old,) = await _openings(client, own)
    assert old["date"] == "2026-02-01"

    # Re-sending the same amount (the edit form always does) changes nothing.
    r = await client.patch(
        f"{API}/accounts/{child['id']}", json={"opening_balance": "500"}, headers=own
    )
    assert r.status_code == 200, r.text
    assert len(await _openings(client, own)) == 1

    r = await client.patch(
        f"{API}/accounts/{child['id']}", json={"opening_balance": "800"}, headers=own
    )
    assert r.status_code == 200, r.text
    assert float(r.json()["current_balance"]) == 800
    assert float(r.json()["opening_balance"]) == 800

    (voided,) = await _openings(client, own, status="void")
    assert voided["id"] == old["id"]
    assert voided["void_reason"] == "opening balance changed"
    (new,) = await _openings(client, own)
    assert new["date"] == "2026-02-01"  # keeps the original date
    assert new["replaces_id"] == old["id"]
    assert _sides(new) == {(child["id"], "debit", 800.0), (acc["3100"]["id"], "credit", 800.0)}

    history = (await client.get(f"{API}/transactions/{new['id']}/history", headers=own)).json()
    assert [h["action"] for h in history] == ["txn.create"]
    history = (await client.get(f"{API}/transactions/{old['id']}/history", headers=own)).json()
    assert [h["action"] for h in history] == ["txn.create", "txn.void"]
    assert history[1]["details"]["reason"] == "opening balance changed"

    # Setting it to zero removes the opening entry altogether.
    r = await client.patch(
        f"{API}/accounts/{child['id']}", json={"opening_balance": "0"}, headers=own
    )
    assert r.status_code == 200, r.text
    assert float(r.json()["current_balance"]) == 0
    assert float(r.json()["opening_balance"]) == 0
    assert await _openings(client, own) == []


async def test_opening_needs_project(env):
    client, _, _ = env
    own, _, acc = await _setup(client, with_project=False)
    r = await client.post(
        f"{API}/accounts",
        json={"name": "Wallet", "parent_account_id": acc["1100"]["id"], "opening_balance": "500"},
        headers=own,
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "create a project first"
    names = {a["name"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert "Wallet" not in names
    # A zero opening balance needs no project.
    r = await client.post(
        f"{API}/accounts",
        json={"name": "Wallet", "parent_account_id": acc["1100"]["id"]},
        headers=own,
    )
    assert r.status_code == 201, r.text


async def test_opening_respects_lock(env):
    client, _, _ = env
    own, _, acc = await _setup(client)
    child = (
        await client.post(
            f"{API}/accounts",
            json={
                "name": "Wallet",
                "parent_account_id": acc["1100"]["id"],
                "opening_balance": "500",
                "opening_as_of": "2026-01-15",
            },
            headers=own,
        )
    ).json()
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": "2026-01-31"}, headers=own
    )
    assert r.status_code == 200, r.text

    r = await client.patch(
        f"{API}/accounts/{child['id']}", json={"opening_balance": "800"}, headers=own
    )
    assert r.status_code == 409, r.text
    assert "Reverse" in r.json()["detail"]
    # Moving it to an unlocked date is refused too: the original is locked.
    r = await client.patch(
        f"{API}/accounts/{child['id']}",
        json={"opening_balance": "800", "opening_as_of": "2026-03-01"},
        headers=own,
    )
    assert r.status_code == 409, r.text
    assert float((await _account(client, own, child["id"]))["current_balance"]) == 500

    # A new opening entry can't be dated into the locked period.
    r = await client.post(
        f"{API}/accounts",
        json={
            "name": "Purse",
            "parent_account_id": acc["1100"]["id"],
            "opening_balance": "100",
            "opening_as_of": "2026-01-20",
        },
        headers=own,
    )
    assert r.status_code == 409, r.text
    assert "2026-01-31" in r.json()["detail"]


async def test_3100_is_system_locked(env):
    client, _, _ = env
    own, _, acc = await _setup(client)
    equity = acc["3100"]
    assert equity["system_locked"] is True
    r = await client.patch(f"{API}/accounts/{equity['id']}", json={"is_active": False}, headers=own)
    assert r.status_code == 400, r.text
    r = await client.patch(
        f"{API}/accounts/{equity['id']}", json={"parent_account_id": acc["3200"]["id"]}, headers=own
    )
    assert r.status_code == 400, r.text
    r = await client.patch(f"{API}/accounts/{equity['id']}", json={"name": "Other"}, headers=own)
    assert r.status_code == 400, r.text
    # The edit form re-sends every field unchanged; that is fine.
    form = {
        "name": "Opening Balance",
        "subtype": "equity",
        "currency": None,
        "parent_account_id": acc["3000"]["id"],
        "opening_balance": "0",
        "is_active": True,
    }
    r = await client.patch(f"{API}/accounts/{equity['id']}", json=form, headers=own)
    assert r.status_code == 200, r.text
    # It can't carry an opening balance of its own.
    r = await client.patch(
        f"{API}/accounts/{equity['id']}", json={"opening_balance": "10"}, headers=own
    )
    assert r.status_code == 400, r.text
