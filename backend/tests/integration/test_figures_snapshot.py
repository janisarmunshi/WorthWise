"""The figures snapshot is deterministic and covers the full, the primary-only and the mixed views.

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


async def test_snapshot_is_deterministic_and_covers_every_view(env):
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

    trip = (await client.post(f"{API}/projects", json={"name": "Trip"}, headers=h)).json()["id"]
    for project, desc, split, amount in (
            (home, "Split", True, "100"), (home, "Plain", False, "50"), (trip, "Trip", True, "10")):
        r = await client.post(f"{API}/transactions", headers=h, json={
            "project_id": project, "date": date(2026, 11, 3).isoformat(), "currency": "INR",
            "status": "posted", "description": desc, "lines": [
                line(codes["5300"], "debit", amount, split),
                line(bank["id"], "credit", amount, split)]})
        assert r.status_code == 201, r.text

    async with sys_sessions() as s:
        hid = (await s.execute(select(Household.id))).scalar_one()

    first = await snapshot(app_sessions, [hid])
    second = await snapshot(app_sessions, [hid])
    assert first == second
    # Home: split 70/30 (100) and plain (50); Trip: split 70/30 (10). Bank credited:
    # full -160, primary-only -(70 + 50 + 7), mixed (full in Home, the first project)
    # -(100 + 50 + 7)
    full = first[str(hid)]["full"]["balances"][bank["id"]]
    visible = first[str(hid)]["visible"]["balances"][bank["id"]]
    mixed = first[str(hid)]["mixed"]["balances"][bank["id"]]
    assert Decimal(full) == Decimal("-160")
    assert Decimal(visible) == Decimal("-127")
    assert Decimal(mixed) == Decimal("-157")
    assert first[str(hid)]["mixed"]["ledgers"][bank["id"]]["closing_balance"] is not None
    assert first[str(hid)]["full"]["ledgers"][bank["id"]]["total_credit"]
