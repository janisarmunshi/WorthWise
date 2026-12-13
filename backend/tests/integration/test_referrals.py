"""Personal referral links: a stable code, who joined through it, never yourself, first day only.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.integration.helpers import API, TEST_DB_URL, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage"]


async def _person(client, sub):
    token = auth(signed(sub, org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    await set_org_currency(client, token)
    return token


async def test_referral_code_is_stable_and_counts_joins(env):
    client, _, _ = env
    a = await _person(client, f"ra-{uuid.uuid4().hex[:6]}")
    first = (await client.get(f"{API}/me/referral", headers=a)).json()
    again = (await client.get(f"{API}/me/referral", headers=a)).json()
    assert first["code"] == again["code"] and len(first["code"]) >= 6
    assert first["link"].endswith(f"/?ref={first['code']}") and first["joined"] == 0
    for i in range(2):
        b = await _person(client, f"rb{i}-{uuid.uuid4().hex[:6]}")
        r = await client.post(f"{API}/me/referred-by", json={"code": first["code"]}, headers=b)
        assert r.status_code == 204, r.text
    assert (await client.get(f"{API}/me/referral", headers=a)).json()["joined"] == 2


async def test_cannot_refer_yourself_or_after_first_day(env):
    client, sysdb, _ = env
    a = await _person(client, f"rs-{uuid.uuid4().hex[:6]}")
    code = (await client.get(f"{API}/me/referral", headers=a)).json()["code"]
    await client.post(f"{API}/me/referred-by", json={"code": code}, headers=a)
    assert (await client.get(f"{API}/me/referral", headers=a)).json()["joined"] == 0
    old_sub = f"ro-{uuid.uuid4().hex[:6]}"
    old = await _person(client, old_sub)
    async with sysdb() as s:
        await s.execute(text("UPDATE app_user SET created_at = now() - interval '3 days' WHERE auth_subject = :s"), {"s": old_sub})
        await s.commit()
    await client.post(f"{API}/me/referred-by", json={"code": code}, headers=old)
    assert (await client.get(f"{API}/me/referral", headers=a)).json()["joined"] == 0
    # unknown codes are ignored quietly
    assert (await client.post(f"{API}/me/referred-by", json={"code": "nope123"}, headers=old)).status_code == 204


async def test_referral_counts_as_the_source_when_there_is_none(env):
    client, sysdb, _ = env
    a = await _person(client, f"rx-{uuid.uuid4().hex[:6]}")
    code = (await client.get(f"{API}/me/referral", headers=a)).json()["code"]
    sub = f"ry-{uuid.uuid4().hex[:6]}"
    b = await _person(client, sub)
    await client.post(f"{API}/me/referred-by", json={"code": code}, headers=b)
    async with sysdb() as s:
        src = (await s.execute(text("SELECT signup_source FROM app_user WHERE auth_subject = :s"), {"s": sub})).scalar()
    assert src == "referral"
