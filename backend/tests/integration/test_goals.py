"""Savings goals."""

from decimal import Decimal

from tests.integration.helpers import API, accounts_by_code, auth, dev, make_org


async def test_goal_lifecycle_and_account_link(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    bank = (await accounts_by_code(client, own))["1110"]["id"]
    r = await client.post(f"{API}/goals", json={"name": "Emergency fund", "target_amount": "300000", "currency": "INR", "target_date": "2027-12-31", "account_id": bank}, headers=own)
    assert r.status_code == 201, r.text
    gid = r.json()["id"]
    assert Decimal(r.json()["target_amount"]) == 300000 and r.json()["account_id"] == bank
    r = await client.patch(f"{API}/goals/{gid}", json={"target_amount": "350000", "target_date": None}, headers=own)
    assert r.status_code == 200 and Decimal(r.json()["target_amount"]) == 350000 and r.json()["target_date"] is None
    assert [g["name"] for g in (await client.get(f"{API}/goals", headers=own)).json()] == ["Emergency fund"]
    assert (await client.delete(f"{API}/goals/{gid}", headers=own)).status_code == 204
    assert (await client.get(f"{API}/goals", headers=own)).json() == []


async def test_a_goal_checks_its_account_and_is_private_to_the_organisation(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    bad = await client.post(f"{API}/goals", json={"name": "X", "target_amount": "1", "currency": "INR", "account_id": "00000000-0000-0000-0000-000000000001"}, headers=own)
    assert bad.status_code == 400
    zero = await client.post(f"{API}/goals", json={"name": "X", "target_amount": "0", "currency": "INR"}, headers=own)
    assert zero.status_code == 422
    gid = (await client.post(f"{API}/goals", json={"name": "Car", "target_amount": "5", "currency": "INR"}, headers=own)).json()["id"]
    other, _ = await make_org(client, currency="INR")
    assert (await client.get(f"{API}/goals", headers=other)).json() == []
    assert (await client.delete(f"{API}/goals/{gid}", headers=other)).status_code == 404


async def test_viewers_cannot_manage_goals(env):
    client, _, _ = env
    own, org = await make_org(client, currency="INR")
    viewer = auth(dev("v1", org, "viewer"))
    assert (await client.post(f"{API}/goals", json={"name": "X", "target_amount": "1", "currency": "INR"}, headers=viewer)).status_code == 403
