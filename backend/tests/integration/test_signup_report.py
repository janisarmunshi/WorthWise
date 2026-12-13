"""First-party sign-up tracking: where people came from, first entries, shared organizations.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage"]


async def _owner(client, sub, source=None):
    org = uuid.uuid4()
    token = auth(signed(sub, org_id=org, org_role="owner", permissions=OWNER))
    await set_org_currency(client, token)
    if source:
        r = await client.post(f"{API}/me/signup-source", json={"source": source}, headers=token)
        assert r.status_code == 204, r.text
    return org, token


async def test_signup_source_first_touch_wins(env):
    client, _, _ = env
    _org, token = await _owner(client, f"s-{uuid.uuid4().hex[:6]}", source="Instagram")
    await client.post(f"{API}/me/signup-source", json={"source": "youtube"}, headers=token)
    admin = auth(signed("pa", org_id=uuid.uuid4(), org_role="owner", permissions=OWNER, product_admin=True))
    report = (await client.get(f"{API}/admin/signups", headers=admin)).json()
    sources = {r["key"]: r for r in report["by_source"]}
    assert sources["instagram"]["signups"] >= 1
    assert "youtube" not in sources


async def test_report_counts_first_entry_and_rejects_bad_source(env):
    client, _, _ = env
    _org, token = await _owner(client, f"e-{uuid.uuid4().hex[:6]}", source="campaign-a")
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=token)).json()["id"]
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=token)).json()}
    r = await client.post(f"{API}/transactions", headers=token, json={
        "project_id": project, "date": date(2026, 12, 1).isoformat(), "currency": "INR", "status": "posted",
        "lines": [{"account_id": codes["5300"], "direction": "debit", "amount": "5"},
                  {"account_id": codes["1110"], "direction": "credit", "amount": "5"}]})
    assert r.status_code == 201, r.text
    admin = auth(signed("pa2", org_id=uuid.uuid4(), org_role="owner", permissions=OWNER, product_admin=True))
    report = (await client.get(f"{API}/admin/signups?days=7", headers=admin)).json()
    row = {r["key"]: r for r in report["by_source"]}["campaign-a"]
    assert row["signups"] == 1 and row["first_entry"] == 1 and row["shared"] == 0
    assert report["totals"]["signups"] >= 1
    bad = await client.post(f"{API}/me/signup-source", json={"source": "<script>"}, headers=token)
    assert bad.status_code == 422


async def test_report_is_for_platform_admins_only(env):
    client, _, _ = env
    _org, token = await _owner(client, f"n-{uuid.uuid4().hex[:6]}")
    assert (await client.get(f"{API}/admin/signups", headers=token)).status_code == 403
