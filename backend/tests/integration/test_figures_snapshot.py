"""The figures snapshot is deterministic and covers the full and the primary-only views.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.household import Household
from scripts.figures_snapshot import snapshot
from tests.integration.helpers import API, TEST_DB_URL, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view",
         "member.manage", "transaction.view_shadow"]


async def test_snapshot_is_deterministic_and_covers_both_views(env):
    client, sys_sessions, app_sessions = env
    org = uuid.uuid4()
    h = auth(signed("fs-owner", org_id=org, org_role="owner", permissions=OWNER))
    await set_org_currency(client, h, "INR")
    home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=h)).json()["id"]
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=h)).json()}
    bank = (await client.post(f"{API}/accounts", headers=h, json={
        "name": "Savings", "parent_account_id": codes["1120"]})).json()

    def line(account, direction, amount, split=True):
        body = {"account_id": account, "direction": direction, "amount": amount}
        if split:
            body.update(split_mode="percent", split_percent="70")
        return body

    for desc, split, amount in (("Split", True, "100"), ("Plain", False, "50")):
        r = await client.post(f"{API}/transactions", headers=h, json={
            "project_id": home, "date": date(2026, 11, 3).isoformat(), "currency": "INR",
            "status": "posted", "description": desc, "lines": [
                line(codes["5300"], "debit", amount, split),
                line(bank["id"], "credit", amount, split)]})
        assert r.status_code == 201, r.text

    async with sys_sessions() as s:
        hid = (await s.execute(select(Household.id))).scalar_one()

    first = await snapshot(app_sessions, [hid])
    second = await snapshot(app_sessions, [hid])
    assert first == second
    # split 70/30 (100) plus the plain entry (50): bank credited: full -150, primary-only -(70 + 50)
    full = first[str(hid)]["full"]["balances"][bank["id"]]
    visible = first[str(hid)]["visible"]["balances"][bank["id"]]
    assert Decimal(full) == Decimal("-150")
    assert Decimal(visible) == Decimal("-120")
    assert first[str(hid)]["full"]["ledgers"][bank["id"]]["total_credit"]
