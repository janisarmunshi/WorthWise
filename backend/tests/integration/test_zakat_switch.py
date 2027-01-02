"""Zakat Manager switch: off by default, per person, records kept when off, refused to support and nominees."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.user import AppUser
from app.models.zakat import ZakatCard, ZakatSettings
from app.services import mailer
from app.services.nominees import run_due, scoped_session
from tests.integration.helpers import API, auth, book, make_org, set_org_currency, signed
from tests.integration.test_zakat_tables import _gold, _household, _me

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage",
         "vault.read", "vault.manage", "transaction.view_shadow", "budget.manage"]


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


async def _switch(client, h, on: bool):
    return await client.put(f"{API}/me/optional-features", json={"zakat_manager": on}, headers=h)


async def test_off_by_default(env):
    client, _, _ = env
    h, _org = await make_org(client, currency="INR")
    me = (await client.get(f"{API}/me", headers=h)).json()
    assert me["zakat_enabled"] is False
    assert (await client.get(f"{API}/me/optional-features", headers=h)).json() == {"zakat_manager": False}
    assert (await client.get(f"{API}/zakat/status", headers=h)).status_code == 404


async def test_switch_on_then_status(env):
    client, sys_sessions, _ = env
    h, _org = await make_org(client, currency="INR")
    r = await _switch(client, h, True)
    assert r.status_code == 200, r.text
    assert r.json() == {"zakat_manager": True}
    assert (await client.get(f"{API}/me", headers=h)).json()["zakat_enabled"] is True
    st = await client.get(f"{API}/zakat/status", headers=h)
    assert st.status_code == 200 and st.json() == {"enabled": True}

    uid = await _me(client, h)
    async with sys_sessions() as s:
        first = (await s.execute(select(AppUser.zakat_enabled_at).where(AppUser.id == uid))).scalar_one()
    assert first is not None
    await _switch(client, h, False)
    await _switch(client, h, True)
    async with sys_sessions() as s:
        again = (await s.execute(select(AppUser.zakat_enabled_at).where(AppUser.id == uid))).scalar_one()
    assert again == first  # the first time only


async def test_switch_off_keeps_records(env):
    client, sys_sessions, _ = env
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    uid = await _me(client, h)
    hh = await _household(sys_sessions, uid)
    gold = await _gold(client, h, b)
    await _switch(client, h, True)
    s = await scoped_session(hh, uid)
    try:
        s.add(ZakatSettings(household_id=hh, user_id=uid, anniversary_month=9, anniversary_day=1))
        s.add(ZakatCard(household_id=hh, user_id=uid, holding_id=gold, share_pct=40))
        await s.commit()
    finally:
        await s.close()

    await _switch(client, h, False)
    assert (await client.get(f"{API}/zakat/status", headers=h)).status_code == 404
    await _switch(client, h, True)
    assert (await client.get(f"{API}/zakat/status", headers=h)).status_code == 200
    async with sys_sessions() as s:
        st = (await s.execute(select(ZakatSettings).where(ZakatSettings.user_id == uid))).scalar_one()
        card = (await s.execute(select(ZakatCard).where(ZakatCard.user_id == uid))).scalar_one()
    assert (st.anniversary_month, st.anniversary_day) == (9, 1)
    assert card.share_pct == 40 and card.holding_id == gold


async def test_acting_as_cannot_switch(env, mails):
    client, _, _ = env
    h, org = await make_org(client, currency="INR")
    acting = auth(signed(f"padm-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), product_admin=True),
                  **{"X-Act-As-Org": str(org)})
    assert (await _switch(client, acting, True)).status_code == 403
    assert (await client.get(f"{API}/zakat/status", headers=acting)).status_code == 404

    # a nominee whose own switch is on still gets 404 while reading the owner's organization
    sub = f"nom-{uuid.uuid4().hex[:6]}"
    nom = auth(signed(sub, org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    await set_org_currency(client, nom)
    assert (await _switch(client, nom, True)).status_code == 200
    assert (await client.get(f"{API}/zakat/status", headers=nom)).status_code == 200
    email = f"{sub}@example.com"
    r = await client.post(f"{API}/nominees", json={"email": email}, headers=h)
    assert r.status_code == 201, r.text
    body = next(b for to, _s, b in mails if to == email and "nominee?token=" in b)
    token = re.search(r"nominee\?token=([A-Za-z0-9_-]+)", body).group(1)
    assert (await client.post(f"{API}/nominations/accept", json={"token": token}, headers=nom)).status_code == 200
    req = await client.post(f"{API}/nominations/{r.json()['id']}/request", headers=nom)
    await run_due(datetime.fromisoformat(req.json()["opens_at"]) + timedelta(seconds=1))
    view = {**nom, "X-Nominee-For": str(org)}
    assert (await client.get(f"{API}/projects", headers=view)).status_code == 200
    assert (await client.get(f"{API}/zakat/status", headers=view)).status_code == 404
    assert (await _switch(client, view, False)).status_code == 403
