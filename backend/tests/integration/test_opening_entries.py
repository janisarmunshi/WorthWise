"""Opening balances are posted entries against 3100 Opening Balance, not a number on the account."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def _setup(client, *, with_project=True):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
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


async def _wallet(client, headers, acc, amount="500", **extra):
    r = await client.post(
        f"{API}/accounts",
        json={
            "name": "Wallet",
            "parent_account_id": acc["1100"]["id"],
            "opening_balance": amount,
            **extra,
        },
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_restricted_manager_rename_keeps_hidden_opening(env):
    client, _, _ = env
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
    mgr = auth(
        signed(
            "mgr",
            org_id=org,
            org_role="editor",
            permissions=["project.manage", "account.manage", "transaction.create"],
        )
    )
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=own)).json()["id"]
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=own)).json()["id"]
    acc = {x["code"]: x for x in (await client.get(f"{API}/accounts", headers=own)).json()}
    wallet = await _wallet(client, own, acc, opening_project_id=a)
    (entry,) = await _openings(client, own)
    # used in B too, so the manager may know the account but not its opening entry
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": b, "date": "2026-03-05", "currency": "INR", "status": "draft",
        "lines": [{"account_id": wallet["id"], "direction": "credit", "amount": "1"},
                  {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "1"}]})
    assert r.status_code == 201, r.text
    assert (await client.get(f"{API}/me", headers=mgr)).status_code == 200
    r = await client.patch(
        f"{API}/members/mgr/access",
        json={"project_access": [{"project_id": b, "access_level": "editor"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text

    seen = await _account(client, mgr, wallet["id"])
    assert float(seen["opening_balance"]) == 0  # the entry's project is hidden (spec 9.1)
    form = {
        "name": "Wallet 2",
        "subtype": None,
        "currency": None,
        "parent_account_id": seen["parent_account_id"],
        "opening_balance": seen["opening_balance"],
        "is_active": True,
    }
    r = await client.patch(f"{API}/accounts/{wallet['id']}", json=form, headers=mgr)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Wallet 2"

    (still,) = await _openings(client, own)
    assert still["id"] == entry["id"]
    assert float((await _account(client, own, wallet["id"]))["opening_balance"]) == 500


async def test_reverse_opening_then_set_again(env):
    client, _, _ = env
    own, _, acc = await _setup(client)
    wallet = await _wallet(client, own, acc)
    (entry,) = await _openings(client, own)
    r = await client.post(f"{API}/transactions/{entry['id']}/reverse", json={}, headers=own)
    assert r.status_code == 201, r.text
    assert r.json()["is_opening"] is True
    seen = await _account(client, own, wallet["id"])
    assert float(seen["opening_balance"]) == 0
    assert float(seen["current_balance"]) == 0

    # Fully reversed: a new opening entry is posted alongside the netted pair.
    r = await client.patch(
        f"{API}/accounts/{wallet['id']}", json={"opening_balance": "300"}, headers=own
    )
    assert r.status_code == 200, r.text
    assert float(r.json()["opening_balance"]) == 300
    assert float(r.json()["current_balance"]) == 300
    posted = await _openings(client, own)
    assert len(posted) == 3
    new = [t for t in posted if t["id"] != entry["id"] and t["reversal_of_id"] is None]
    assert len(new) == 1 and new[0]["description"] == "Opening balance"
    assert _sides(new[0]) == {(wallet["id"], "debit", 300.0), (acc["3100"]["id"], "credit", 300.0)}

    # The entry/reversal pair cancels, so the form edits the one remaining entry (void+replace).
    r = await client.patch(
        f"{API}/accounts/{wallet['id']}", json={"opening_balance": "400"}, headers=own
    )
    assert r.status_code == 200, r.text
    assert float(r.json()["opening_balance"]) == 400
    assert float(r.json()["current_balance"]) == 400
    posted = await _openings(client, own)
    assert len(posted) == 3  # entry + reversal + the replacement of the re-set entry
    latest = [t for t in posted if t["replaces_id"] == new[0]["id"]]
    assert len(latest) == 1 and _sides(latest[0]) == {
        (wallet["id"], "debit", 400.0), (acc["3100"]["id"], "credit", 400.0)
    }
    voided = await _openings(client, own, status="void")
    assert [t["id"] for t in voided] == [new[0]["id"]]


async def test_correct_opening_entry_keeps_it_opening(env):
    client, _, _ = env
    own, project, acc = await _setup(client)
    wallet = await _wallet(client, own, acc, opening_as_of="2026-02-01")
    (entry,) = await _openings(client, own)
    body = {
        "project_id": project,
        "date": "2026-02-01",
        "currency": "INR",
        "status": "posted",
        "description": "Opening balance",
        "lines": [
            {"account_id": wallet["id"], "direction": "debit", "amount": "250"},
            {"account_id": acc["3100"]["id"], "direction": "credit", "amount": "250"},
        ],
    }
    r = await client.post(f"{API}/transactions/{entry['id']}/correct", json=body, headers=own)
    assert r.status_code == 201, r.text
    assert r.json()["is_opening"] is True
    seen = await _account(client, own, wallet["id"])
    assert float(seen["opening_balance"]) == 250
    assert float(seen["current_balance"]) == 250
    # A single opening entry again, so the account form can replace it as usual.
    r = await client.patch(
        f"{API}/accounts/{wallet['id']}", json={"opening_balance": "260"}, headers=own
    )
    assert r.status_code == 200, r.text
    assert float(r.json()["opening_balance"]) == 260


async def test_opening_refused_on_income_and_expense(env):
    client, _, _ = env
    own, _, acc = await _setup(client)
    for parent in ("5000", "4000"):
        r = await client.post(
            f"{API}/accounts",
            json={"name": "X", "parent_account_id": acc[parent]["id"], "opening_balance": "100"},
            headers=own,
        )
        assert r.status_code == 400, r.text
        assert (
            r.json()["detail"] == "opening balances apply to asset, liability and equity accounts"
        )


def _opening_body(project, lines):
    return {
        "project_id": project, "date": "2026-02-01", "currency": "INR", "status": "posted",
        "description": "Opening balance", "lines": lines,
    }


async def test_opening_edit_refuses_hidden_amounts(env):
    """A restricted member can't void+replace an opening entry carrying amounts they can't see."""
    client, _, _ = env
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
    perms = ["project.manage", "account.manage", "transaction.create", "transaction.view_shadow"]
    mgr = auth(signed("mgr", org_id=org, org_role="editor", permissions=perms))
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    acc = {x["code"]: x for x in (await client.get(f"{API}/accounts", headers=own)).json()}
    wallet = await _wallet(client, own, acc, opening_as_of="2026-02-01")
    (entry,) = await _openings(client, own)
    split = {"amount": "500", "split_mode": "absolute", "split_primary": "300"}
    body = _opening_body(project, [
        {"account_id": wallet["id"], "direction": "debit", **split},
        {"account_id": acc["3100"]["id"], "direction": "credit", **split},
    ])
    r = await client.post(f"{API}/transactions/{entry['id']}/correct", json=body, headers=own)
    assert r.status_code == 201, r.text
    hidden_id = r.json()["id"]
    assert (await client.get(f"{API}/me", headers=mgr)).status_code == 200
    r = await client.patch(
        f"{API}/members/mgr/access",
        json={"project_access": [{"project_id": project, "access_level": "editor"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    assert float((await _account(client, mgr, wallet["id"]))["opening_balance"]) == 300

    r = await client.patch(
        f"{API}/accounts/{wallet['id']}", json={"opening_balance": "800"}, headers=mgr
    )
    assert r.status_code == 403 and r.json()["detail"] == "locked entries", r.text
    (still,) = await _openings(client, own)
    assert still["id"] == hidden_id
    assert float((await _account(client, own, wallet["id"]))["opening_balance"]) == 500


async def test_opening_edit_refuses_entry_with_other_accounts(env):
    client, _, _ = env
    own, project, acc = await _setup(client)
    wallet = await _wallet(client, own, acc, opening_as_of="2026-02-01")
    (entry,) = await _openings(client, own)
    body = _opening_body(project, [
        {"account_id": wallet["id"], "direction": "debit", "amount": "500"},
        {"account_id": acc["3100"]["id"], "direction": "credit", "amount": "400"},
        {"account_id": acc["1110"]["id"], "direction": "credit", "amount": "100"},
    ])
    r = await client.post(f"{API}/transactions/{entry['id']}/correct", json=body, headers=own)
    assert r.status_code == 201, r.text
    r = await client.patch(
        f"{API}/accounts/{wallet['id']}", json={"opening_balance": "600"}, headers=own
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == "opening entries were changed from the ledger; adjust them there"
    assert float((await _account(client, own, wallet["id"]))["opening_balance"]) == 500


async def test_moving_the_opening_to_another_project_keeps_the_amount(env):
    """The edit form sends the same amount with only a new project: the entry moves."""
    client, _, _ = env
    own, a, acc = await _setup(client)
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=own)).json()["id"]
    wallet = await _wallet(client, own, acc, opening_project_id=a)
    (entry,) = await _openings(client, own)

    seen = await _account(client, own, wallet["id"])
    r = await client.patch(
        f"{API}/accounts/{wallet['id']}",
        json={"opening_balance": seen["opening_balance"], "opening_project_id": b},
        headers=own,
    )
    assert r.status_code == 200, r.text
    assert float(r.json()["opening_balance"]) == 500
    assert float(r.json()["current_balance"]) == 500

    (moved,) = await _openings(client, own)
    assert moved["project_id"] == b
    assert moved["date"] == entry["date"]
    assert _sides(moved) == _sides(entry)
    (voided,) = await _openings(client, own, status="void")
    assert voided["id"] == entry["id"]


async def test_resaving_without_a_project_leaves_the_opening_alone(env):
    client, _, _ = env
    own, a, acc = await _setup(client)
    wallet = await _wallet(client, own, acc, opening_project_id=a)
    (entry,) = await _openings(client, own)
    r = await client.patch(
        f"{API}/accounts/{wallet['id']}", json={"opening_balance": "500", "name": "Wallet 2"}, headers=own
    )
    assert r.status_code == 200, r.text
    (still,) = await _openings(client, own)
    assert still["id"] == entry["id"]
