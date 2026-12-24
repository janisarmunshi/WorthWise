"""Heading accounts refuse postings; the owner-set lock date freezes the books."""

from __future__ import annotations

import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def _setup(client, org=None):
    org = org or uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    accounts = (await client.get(f"{API}/accounts", headers=own)).json()
    return org, own, project, {a["code"]: a for a in accounts}


def _txn(project, debit_id, credit_id, day="2026-03-01", status="posted"):
    return {
        "project_id": project,
        "date": day,
        "currency": "INR",
        "status": status,
        "lines": [
            {"account_id": debit_id, "direction": "debit", "amount": "100"},
            {"account_id": credit_id, "direction": "credit", "amount": "100"},
        ],
    }


async def test_heading_refuses_new_postings(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    assert acc["5000"]["is_heading"] is True
    assert acc["5300"]["is_heading"] is False
    r = await client.post(
        f"{API}/transactions", json=_txn(project, acc["5000"]["id"], acc["1120"]["id"]), headers=own
    )
    assert r.status_code == 400, r.text
    assert "heading account" in r.json()["detail"]
    r = await client.post(
        f"{API}/transactions", json=_txn(project, acc["5300"]["id"], acc["1120"]["id"]), headers=own
    )
    assert r.status_code == 201, r.text


async def test_import_rejects_heading_rows(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    body = {
        "project_id": project,
        "source_account_id": acc["1120"]["id"],
        "currency": "INR",
        "rows": [
            {"date": "2026-03-01", "amount": "-10", "payee_name": "A", "account_id": acc["5300"]["id"]},
            {"date": "2026-03-02", "amount": "-20", "payee_name": "B", "account_id": acc["5000"]["id"]},
        ],
    }
    r = await client.post(f"{API}/transactions/import/confirm", json=body, headers=own)
    assert r.status_code == 400, r.text
    assert "row 2" in r.json()["detail"] and "Expenses" in r.json()["detail"] and "5000" not in r.json()["detail"]
    r = await client.get(f"{API}/transactions", headers=own)
    assert r.json() == []


async def test_deactivate_refused_with_active_children_or_balance(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    off = {"is_active": False}
    r = await client.patch(f"{API}/accounts/{acc['5000']['id']}", json=off, headers=own)
    assert r.status_code == 400, r.text
    r = await client.post(
        f"{API}/transactions", json=_txn(project, acc["5300"]["id"], acc["1120"]["id"]), headers=own
    )
    assert r.status_code == 201, r.text
    r = await client.patch(f"{API}/accounts/{acc['5300']['id']}", json=off, headers=own)
    assert r.status_code == 400, r.text
    r = await client.patch(f"{API}/accounts/{acc['5400']['id']}", json=off, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["is_heading"] is False


async def test_child_under_account_with_postings_allowed(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    r = await client.post(
        f"{API}/transactions", json=_txn(project, acc["5300"]["id"], acc["1120"]["id"]), headers=own
    )
    assert r.status_code == 201, r.text
    r = await client.post(
        f"{API}/accounts", json={"name": "Veg", "parent_account_id": acc["5300"]["id"]}, headers=own
    )
    assert r.status_code == 201, r.text
    accounts = (await client.get(f"{API}/accounts", headers=own)).json()
    parent = next(a for a in accounts if a["code"] == "5300")
    assert parent["is_heading"] is True
    assert parent["current_balance"] == "100.0000" or float(parent["current_balance"]) == 100


async def test_lock_date_owner_only(env):
    client, _, _ = env
    org, own, _, _ = await _setup(client)
    admin = auth(dev("adm", org, "admin"))
    viewer = auth(dev("vw", org, "viewer"))
    body = {"lock_date": "2026-01-31"}
    r = await client.put(f"{API}/households/current/lock-date", json=body, headers=admin)
    assert r.status_code == 403, r.text
    r = await client.put(f"{API}/households/current/lock-date", json=body, headers=own)
    assert r.status_code == 200, r.text
    assert r.json() == body
    r = await client.get(f"{API}/households/current/lock-date", headers=viewer)
    assert r.status_code == 200, r.text
    assert r.json() == body
    r = await client.put(f"{API}/households/current/lock-date", json={"lock_date": None}, headers=own)
    assert r.json() == {"lock_date": None}


async def test_lock_blocks_create_post_and_import(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    leaf, bank = acc["5300"]["id"], acc["1120"]["id"]
    draft = await client.post(
        f"{API}/transactions", json=_txn(project, leaf, bank, "2026-01-10", "draft"), headers=own
    )
    assert draft.status_code == 201, draft.text
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": "2026-01-31"}, headers=own
    )
    assert r.status_code == 200, r.text

    r = await client.post(
        f"{API}/transactions", json=_txn(project, leaf, bank, "2026-01-15"), headers=own
    )
    assert r.status_code == 409, r.text
    r = await client.post(f"{API}/transactions/{draft.json()['id']}/post", headers=own)
    assert r.status_code == 409, r.text
    body = {
        "project_id": project,
        "source_account_id": bank,
        "currency": "INR",
        "rows": [
            {"date": "2026-02-05", "amount": "-5", "payee_name": "ok", "account_id": leaf},
            {"date": "2026-01-20", "amount": "-10", "payee_name": "A", "account_id": leaf},
        ],
    }
    r = await client.post(f"{API}/transactions/import/confirm", json=body, headers=own)
    assert r.status_code == 409, r.text
    assert "row 2" in r.json()["detail"]
    r = await client.post(
        f"{API}/transactions", json=_txn(project, leaf, bank, "2026-02-01"), headers=own
    )
    assert r.status_code == 201, r.text
    listed = (await client.get(f"{API}/transactions", headers=own)).json()
    assert len(listed) == 2  # the draft and the 2026-02-01 entry; nothing imported


async def test_drafts_checked_for_lock_and_headings(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": "2026-01-31"}, headers=own
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{API}/transactions",
        json=_txn(project, acc["5300"]["id"], acc["1120"]["id"], "2026-01-10", "draft"),
        headers=own,
    )
    assert r.status_code == 409, r.text
    r = await client.post(
        f"{API}/transactions",
        json=_txn(project, acc["5000"]["id"], acc["1120"]["id"], "2026-03-01", "draft"),
        headers=own,
    )
    assert r.status_code == 400, r.text
    assert "heading account" in r.json()["detail"]


def _rule(account_id, field="category_account_id"):
    return {
        "conditions": [{"field": "payee_name", "op": "contains", "value": "shop"}],
        "actions": [{"field": field, "value": account_id}],
    }


async def test_rules_cannot_target_heading_accounts(env):
    client, _, _ = env
    _, own, _, acc = await _setup(client)
    r = await client.post(f"{API}/rules", json=_rule(acc["5000"]["id"]), headers=own)
    assert r.status_code == 400, r.text
    assert "heading account" in r.json()["detail"]
    r = await client.post(f"{API}/rules", json=_rule(acc["5300"]["id"]), headers=own)
    assert r.status_code == 201, r.text
    r = await client.patch(
        f"{API}/rules/{r.json()['id']}",
        json={"actions": [{"field": "account_id", "value": acc["1000"]["id"]}]},
        headers=own,
    )
    assert r.status_code == 400, r.text


async def test_import_preview_does_not_suggest_heading(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    r = await client.post(f"{API}/rules", json=_rule(acc["5300"]["id"]), headers=own)
    assert r.status_code == 201, r.text
    form = {
        "project_id": project,
        "source_account_id": acc["1120"]["id"],
        "currency": "INR",
        "date_column": "date",
        "amount_column": "amount",
        "payee_column": "payee",
    }
    csv = b"date,amount,payee\n2026-03-01,-10,corner shop\n"

    async def preview():
        r = await client.post(
            f"{API}/transactions/import/preview", data=form,
            files={"file": ("a.csv", csv, "text/csv")}, headers=own,
        )
        assert r.status_code == 200, r.text
        return r.json()["rows"][0]["account_id"]

    assert await preview() == acc["5300"]["id"]
    r = await client.post(
        f"{API}/accounts", json={"name": "Veg", "parent_account_id": acc["5300"]["id"]}, headers=own
    )
    assert r.status_code == 201, r.text
    assert await preview() is None


async def test_import_audits_each_created_transaction(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    body = {
        "project_id": project,
        "source_account_id": acc["1120"]["id"],
        "currency": "INR",
        "rows": [
            {"date": "2026-03-01", "amount": "-10", "payee_name": "A", "account_id": acc["5300"]["id"]},
            {"date": "2026-03-02", "amount": "25", "payee_name": "B", "account_id": acc["5300"]["id"]},
        ],
    }
    r = await client.post(f"{API}/transactions/import/confirm", json=body, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["created_count"] == 2
    txns = (await client.get(f"{API}/transactions", headers=own)).json()
    assert len(txns) == 2
    for t in txns:
        hist = (await client.get(f"{API}/transactions/{t['id']}/history", headers=own)).json()
        assert [h["action"] for h in hist] == ["txn.create"], hist
        assert hist[0]["details"]["source"] == "import"
        assert hist[0]["details"]["line_count"] == 2
