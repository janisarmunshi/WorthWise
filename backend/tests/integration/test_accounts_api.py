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
