"""Zakat tables: per-household isolation, one card per person per asset, and the value checks."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models.zakat import ZakatCard, ZakatSettings
from app.services.nominees import scoped_session
from tests.integration.helpers import API, book, make_org


async def _me(client, h):
    return uuid.UUID((await client.get(f"{API}/me", headers=h)).json()["id"])


async def _household(sys_sessions, user_id):
    from app.models.household import HouseholdMember

    async with sys_sessions() as s:
        return (await s.execute(select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id))).scalar_one()


async def _gold(client, h, b):
    r = await client.post(f"{API}/holdings", json={"name": "Gold", "kind": "gold", "project_id": b["project"], "currency": "INR"}, headers=h)
    assert r.status_code in (200, 201), r.text
    return uuid.UUID(r.json()["id"])


async def _setup(client, sys_sessions):
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    uid = await _me(client, h)
    hh = await _household(sys_sessions, uid)
    return h, b, uid, hh


async def _add(hh, uid, *rows, expect_error=None):
    s = await scoped_session(hh, uid)
    try:
        for r in rows:
            s.add(r)
        if expect_error:
            with pytest.raises(expect_error):
                await s.commit()
        else:
            await s.commit()
    finally:
        await s.close()


async def test_rls_isolates_households(env):
    client, sys_sessions, _ = env
    h, b, uid, hh = await _setup(client, sys_sessions)
    gold = await _gold(client, h, b)
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=uid, holding_id=gold, share_pct=50))
    _h2, _b2, uid2, hh2 = await _setup(client, sys_sessions)
    s = await scoped_session(hh2, uid2)
    try:
        assert (await s.execute(select(ZakatCard))).scalars().all() == []
    finally:
        await s.close()
    s = await scoped_session(hh, uid)
    try:
        assert len((await s.execute(select(ZakatCard))).scalars().all()) == 1
    finally:
        await s.close()


async def test_card_needs_exactly_one_target(env):
    client, sys_sessions, _ = env
    h, b, uid, hh = await _setup(client, sys_sessions)
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=uid), expect_error=IntegrityError)
    gold = await _gold(client, h, b)
    acct = (await client.get(f"{API}/accounts", headers=h)).json()[0]["id"]
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=uid, holding_id=gold, account_id=uuid.UUID(acct)),
               expect_error=IntegrityError)


async def test_one_card_per_person_per_asset(env):
    client, sys_sessions, _ = env
    h, b, uid, hh = await _setup(client, sys_sessions)
    gold = await _gold(client, h, b)
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=uid, holding_id=gold))
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=uid, holding_id=gold), expect_error=IntegrityError)
    # another person may keep their own card on the same gold
    from app.models.user import AppUser

    async with sys_sessions() as s:
        other = AppUser(auth_subject=f"zk-{uuid.uuid4().hex[:8]}", email=None)
        s.add(other)
        await s.commit()
        other_id = other.id
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=other_id, holding_id=gold))


@pytest.mark.parametrize("bad", [
    {"share_pct": 101},
    {"weight_allowance_pct": -1},
])
async def test_card_checks(env, bad):
    client, sys_sessions, _ = env
    h, b, uid, hh = await _setup(client, sys_sessions)
    gold = await _gold(client, h, b)
    await _add(hh, uid, ZakatCard(household_id=hh, user_id=uid, holding_id=gold, **bad), expect_error=(IntegrityError, DBAPIError))


@pytest.mark.parametrize("bad", [
    {"day_offset": 3},
    {"anniversary_month": 13, "anniversary_day": 1},
    {"anniversary_month": 8, "anniversary_day": 31},
    {"remind_days": [5]},
    {"calendar": "gregorian"},
])
async def test_settings_checks(env, bad):
    client, sys_sessions, _ = env
    _h, _b, uid, hh = await _setup(client, sys_sessions)
    await _add(hh, uid, ZakatSettings(household_id=hh, user_id=uid, **bad), expect_error=(IntegrityError, DBAPIError))


async def test_one_settings_row_per_person(env):
    client, sys_sessions, _ = env
    _h, _b, uid, hh = await _setup(client, sys_sessions)
    await _add(hh, uid, ZakatSettings(household_id=hh, user_id=uid))
    await _add(hh, uid, ZakatSettings(household_id=hh, user_id=uid), expect_error=IntegrityError)


async def test_switch_is_off_by_default(env):
    client, sys_sessions, _ = env
    _h, _b, uid, _hh = await _setup(client, sys_sessions)
    from app.models.user import AppUser

    async with sys_sessions() as s:
        user = (await s.execute(select(AppUser).where(AppUser.id == uid))).scalar_one()
        assert user.zakat_enabled is False and user.zakat_enabled_at is None
