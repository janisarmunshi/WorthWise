"""Automatic account codes and inherited type for sub-accounts."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def _owner_and_5100(client):
    headers = auth(dev("acc-owner", uuid.uuid4(), "owner"))
    r = await client.get(f"{API}/accounts", headers=headers)
    assert r.status_code == 200, r.text
    parent = next(a for a in r.json() if a["code"] == "5100")
    return headers, parent


async def test_child_account_gets_next_code_and_inherits_type(env):
    client, _, _ = env
    headers, parent = await _owner_and_5100(client)
    body = {"name": "Maid's salary", "parent_account_id": parent["id"]}
    r = await client.post(f"{API}/accounts", json=body, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["code"] == "5110"
    assert r.json()["type"] == "expense"
    assert r.json()["normal_balance"] == "debit"
    r = await client.post(f"{API}/accounts", json={**body, "name": "Driver"}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["code"] == "5120"


async def test_explicit_code_still_allowed_and_unique(env):
    client, _, _ = env
    headers, _ = await _owner_and_5100(client)
    body = {"code": "7777", "name": "Custom", "type": "asset", "normal_balance": "debit"}
    r = await client.post(f"{API}/accounts", json=body, headers=headers)
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/accounts", json=body, headers=headers)
    assert r.status_code == 409, r.text


async def test_top_level_requires_type_and_defaults_normal_balance(env):
    client, _, _ = env
    headers, _ = await _owner_and_5100(client)
    r = await client.post(f"{API}/accounts", json={"name": "No type"}, headers=headers)
    assert r.status_code == 422, r.text
    r = await client.post(f"{API}/accounts", json={"name": "Loan", "type": "liability"}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["normal_balance"] == "credit"
    assert r.json()["code"].startswith("2")


async def test_next_code_preview(env):
    client, _, _ = env
    headers, parent = await _owner_and_5100(client)
    r = await client.get(
        f"{API}/accounts/next-code", params={"parent_account_id": parent["id"]}, headers=headers
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"code": "5110"}
    r = await client.get(f"{API}/accounts/next-code", params={"type": "expense"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["code"].startswith("5")


async def test_concurrent_children_get_distinct_codes(env):
    client, _, _ = env
    headers, parent = await _owner_and_5100(client)
    body = {"name": "Concurrent", "parent_account_id": parent["id"]}
    rs = await asyncio.gather(
        client.post(f"{API}/accounts", json=body, headers=headers),
        client.post(f"{API}/accounts", json=body, headers=headers),
    )
    assert [r.status_code for r in rs] == [201, 201], [r.text for r in rs]
    assert rs[0].json()["code"] != rs[1].json()["code"]


async def test_rename_keeps_code_and_code_cannot_be_changed(env):
    client, _, _ = env
    headers, parent = await _owner_and_5100(client)
    created = (
        await client.post(
            f"{API}/accounts",
            json={"name": "Maid's salary", "parent_account_id": parent["id"]},
            headers=headers,
        )
    ).json()
    url = f"{API}/accounts/{created['id']}"

    # Renaming works and leaves the code alone.
    r = await client.patch(url, json={"name": "Housemaid salary"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Housemaid salary"
    assert r.json()["code"] == created["code"]

    # The code (and the accounting nature) are not editable: refused, not silently ignored.
    for field, value in (("code", "9999"), ("type", "asset"), ("normal_balance", "credit")):
        r = await client.patch(url, json={field: value}, headers=headers)
        assert r.status_code == 422, (field, r.text)
    listed = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=headers)).json()}
    assert listed[created["id"]]["code"] == created["code"]
    assert listed[created["id"]]["name"] == "Housemaid salary"


async def test_system_account_cannot_be_renamed(env):
    client, _, _ = env
    headers = auth(dev("acc-owner-sys", uuid.uuid4(), "owner"))
    accounts = (await client.get(f"{API}/accounts", headers=headers)).json()
    opening = next(a for a in accounts if a["code"] == "3100")
    assert opening["system_locked"] is True
    r = await client.patch(f"{API}/accounts/{opening['id']}", json={"name": "Renamed"}, headers=headers)
    assert r.status_code == 400, r.text
    assert "cannot be renamed" in r.text
    # Re-sending the same name (the edit form re-sends every field) is fine.
    r = await client.patch(f"{API}/accounts/{opening['id']}", json={"name": opening["name"]}, headers=headers)
    assert r.status_code == 200, r.text
