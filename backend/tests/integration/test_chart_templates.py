"""Chart templates added during set-up: additive, by code, safe to repeat."""

from tests.integration.helpers import API, accounts_by_code, make_org


async def test_family_template_adds_a_group_and_leaves_the_rest_alone(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    before = await accounts_by_code(client, own)
    r = await client.post(f"{API}/accounts/apply-template", json={"template": "family"}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json() == {"created": 10, "skipped": 0}
    after = await accounts_by_code(client, own)
    assert set(before) < set(after) and len(after) == len(before) + 10
    assert after["5810"]["name"] == "Education" and after["5810"]["parent_account_id"] == after["5800"]["id"]
    assert after["5800"]["parent_account_id"] == after["5000"]["id"] and after["5800"]["is_heading"]
    # accounts the Personal chart already posts to stay postable
    assert not after["5100"]["is_heading"] and not after["4100"]["is_heading"]
    assert after["4500"]["type"] == "income" and after["1500"]["type"] == "asset"


async def test_applying_twice_or_adding_another_template_never_duplicates(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    await client.post(f"{API}/accounts/apply-template", json={"template": "business"}, headers=own)
    again = await client.post(f"{API}/accounts/apply-template", json={"template": "business"}, headers=own)
    assert again.json() == {"created": 0, "skipped": 13}
    # family shares codes with business: only what is free is added
    other = await client.post(f"{API}/accounts/apply-template", json={"template": "family"}, headers=own)
    assert other.json()["created"] == 0 or other.json()["skipped"] > 0
    codes = [a["code"] for a in (await client.get(f"{API}/accounts", headers=own)).json()]
    assert len(codes) == len(set(codes))


async def test_personal_adds_nothing_and_unknown_templates_are_refused(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    ok = await client.post(f"{API}/accounts/apply-template", json={"template": "personal"}, headers=own)
    assert ok.json() == {"created": 0, "skipped": 0}
    bad = await client.post(f"{API}/accounts/apply-template", json={"template": "casino"}, headers=own)
    assert bad.status_code == 422
