"""A backup restores into a new, empty organization with the same books; it never overwrites real data.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import json
import uuid
from datetime import date

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage",
         "budget.manage", "transaction.view_shadow", "instrument.manage", "vault.read", "vault.manage"]


async def _owner(client, currency="INR"):
    org = uuid.uuid4()
    h = auth(signed(f"bk-{uuid.uuid4().hex[:6]}", org_id=org, org_role="owner", permissions=OWNER))
    if currency:
        await set_org_currency(client, h, currency)
    else:
        await client.get(f"{API}/me", headers=h)
    return org, h


async def _books(client, h):
    home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=h)).json()["id"]
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=h)).json()}
    bank = (await client.post(f"{API}/accounts", headers=h, json={
        "name": "Savings", "parent_account_id": codes["1120"], "opening_balance": "1000", "opening_project_id": home})).json()
    for amount in ("120", "80"):
        r = await client.post(f"{API}/transactions", headers=h, json={
            "project_id": home, "date": date(2026, 11, 3).isoformat(), "currency": "INR", "status": "posted",
            "description": "Groceries", "lines": [
                {"account_id": codes["5300"], "direction": "debit", "amount": amount},
                {"account_id": bank["id"], "direction": "credit", "amount": amount}]})
        assert r.status_code == 201, r.text
    r = await client.post(f"{API}/recurring", headers=h, json={
        "name": "Rent", "project_id": home, "currency": "INR", "kind": "rent", "frequency": "monthly",
        "start_date": "2027-01-01", "lines": [
            {"account_id": codes["5100"], "direction": "debit", "amount": "500"},
            {"account_id": bank["id"], "direction": "credit", "amount": "500"}]})
    assert r.status_code == 201, r.text
    await client.post(f"{API}/budgets", headers=h, json={"project_id": home, "name": "Monthly", "period": "2026-11", "limit_amount": "900"})
    await client.post(f"{API}/goals", headers=h, json={"name": "Buffer", "target_amount": "5000", "currency": "INR", "account_id": bank["id"]})
    await client.post(f"{API}/vaults", headers=h, json={"name": "Bank login", "value": "never-in-backups"})
    return home, bank


async def test_backup_restores_into_an_empty_organization(env):
    client, _, _ = env
    _org, a = await _owner(client)
    await _books(client, a)
    backup = await client.get(f"{API}/export/data", headers=a)
    assert backup.status_code == 200 and "never-in-backups" not in backup.text

    _org2, b = await _owner(client, currency=None)  # brand new, not even set up
    assert (await client.get(f"{API}/restore/possible", headers=b)).json() == {"possible": True}
    r = await client.post(f"{API}/restore", headers=b, files={"file": ("backup.json", backup.content, "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["restored"]["transaction"] == 3  # two entries and the opening balance

    # same books on the other side
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=b)).json()] == ["Home"]
    txns = (await client.get(f"{API}/transactions", headers=b)).json()
    a_txns = (await client.get(f"{API}/transactions", headers=a)).json()
    shape = lambda ts: sorted((t["date"], t.get("description") or "", t["status"]) for t in ts)  # noqa: E731
    assert shape(txns) == shape(a_txns)
    rec = (await client.get(f"{API}/recurring", headers=b)).json()
    b_accounts = {x["id"] for x in (await client.get(f"{API}/accounts", headers=b)).json()}
    assert len(rec) == 1 and all(ln["account_id"] in b_accounts for ln in rec[0]["lines"])  # links point at new rows
    settings = (await client.get(f"{API}/households/current/settings", headers=b)).json()
    assert settings["base_currency"] == "INR"
    assert (await client.get(f"{API}/restore/possible", headers=b)).json() == {"possible": False}


async def test_restore_refuses_an_organization_with_data_or_a_bad_file(env):
    client, _, _ = env
    _org, a = await _owner(client)
    await _books(client, a)
    backup = (await client.get(f"{API}/export/data", headers=a)).content
    r = await client.post(f"{API}/restore", headers=a, files={"file": ("b.json", backup, "application/json")})
    assert r.status_code == 400 and "empty" in r.json()["detail"]
    _org2, b = await _owner(client, currency=None)
    bad = await client.post(f"{API}/restore", headers=b, files={"file": ("b.json", json.dumps({"x": 1}).encode(), "application/json")})
    assert bad.status_code == 400 and "not a WorthWise backup" in bad.json()["detail"]


async def test_only_the_owner_restores(env):
    client, _, _ = env
    org, a = await _owner(client)
    backup = (await client.get(f"{API}/export/data", headers=a)).content
    admin = auth(signed(f"ad-{uuid.uuid4().hex[:6]}", org_id=org, org_role="admin", permissions=OWNER))
    r = await client.post(f"{API}/restore", headers=admin, files={"file": ("b.json", backup, "application/json")})
    assert r.status_code == 403
