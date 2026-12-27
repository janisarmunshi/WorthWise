"""Support (a product admin acting as an organisation through ``X-Act-As-Org``) can look, never change.

Every request is still audited, including refused ones. The recurring worker, which builds its own
acting-as context with no request, is not affected (its own tests cover it).
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import func, select

from app.models.audit_log import AuditLog
from tests.integration.helpers import API, auth, book, make_org, post_txn, signed

READ_ONLY = "Support access is read-only"


async def _world(client):
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await post_txn(client, own, b, "40.00")
    assert r.status_code == 201, r.text
    support = auth(signed(f"sup-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), product_admin=True),
                   **{"X-Act-As-Org": str(org)})
    return own, org, b, r.json(), support


async def test_support_reads_entries_and_reports_with_full_amounts(env):
    client, _, _ = env
    _own, _org, _b, txn, support = await _world(client)
    r = await client.get(f"{API}/transactions/{txn['id']}", headers=support)
    assert r.status_code == 200, r.text
    assert {Decimal(ln["amount"]) for ln in r.json()["lines"]} == {Decimal("40")}
    listed = await client.get(f"{API}/transactions", headers=support)
    assert listed.status_code == 200 and [t["id"] for t in listed.json()] == [txn["id"]]
    assert (await client.get(f"{API}/reports/trial-balance", params={"date_to": "2026-12-31"}, headers=support)).status_code == 200


async def test_support_cannot_change_anything(env):
    client, _, _ = env
    _own, _org, b, txn, support = await _world(client)
    attempts = [
        post_txn(client, support, b, "5.00"),
        client.patch(f"{API}/transactions/{txn['id']}", json={"memo": "x"}, headers=support),
        client.post(f"{API}/transactions/{txn['id']}/void", json={"reason": "test"}, headers=support),
        client.delete(f"{API}/transactions/{txn['id']}/attachment", headers=support),
        client.post(f"{API}/todos", json={"title": "x"}, headers=support),
        client.put(f"{API}/households/current/lock-date", json={"lock_date": "2026-01-01"}, headers=support),
        client.post(f"{API}/exchange-rates/refresh", headers=support),
        client.post(f"{API}/vaults/{uuid.uuid4()}/reveal", headers=support),
        client.post(f"{API}/projects", json={"name": "by support"}, headers=support),
    ]
    for call in attempts:
        r = await call
        assert r.status_code == 403, (r.request.method, r.request.url.path, r.status_code, r.text)
        assert r.json()["detail"] == READ_ONLY


async def test_support_cannot_export(env):
    client, _, _ = env
    *_, support = await _world(client)
    for path in ("/export/data", "/export/transactions.csv"):
        r = await client.get(f"{API}{path}", headers=support)
        assert r.status_code == 403, (path, r.text)


async def test_a_refused_change_is_still_audited(env):
    client, sys_sessions, _ = env
    _own, org, _b, txn, support = await _world(client)
    r = await client.post(f"{API}/transactions/{txn['id']}/void", json={"reason": "test"}, headers=support)
    assert r.status_code == 403
    async with sys_sessions() as s:
        rows = (await s.execute(select(AuditLog.method).where(
            AuditLog.action == "act_as", AuditLog.target_org_id == org))).scalars().all()
        still = (await s.execute(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "act_as"))).scalar_one()
    assert "POST" in rows and still >= 1
    got = await client.get(f"{API}/transactions/{txn['id']}", headers=support)
    assert got.status_code == 200 and got.json()["status"] == "posted"  # not voided


async def test_support_reads_an_account_ledger_but_cannot_download_it(env):
    client, _, _ = env
    own, _org, b, _txn, support = await _world(client)
    account = b["cash"]
    path = f"{API}/accounts/{account}/ledger"
    assert (await client.get(path, headers=support)).status_code == 200
    r = await client.get(path, params={"format": "csv"}, headers=support)
    assert r.status_code == 403 and r.json()["detail"] == "Support can't download an account's ledger"
    assert (await client.get(path, params={"format": "csv"}, headers=own)).status_code == 200  # owners still can
