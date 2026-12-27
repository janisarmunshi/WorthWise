"""The notification queue table: each organisation sees only its own rows; keys and statuses are checked."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.notification import Notification
from app.models.user import AppUser
from app.services.nominees import scoped_session
from tests.integration.helpers import API, make_org


async def _org(client):
    h, org = await make_org(client)
    me = (await client.get(f"{API}/me", headers=h)).json()
    return uuid.UUID(str(org)), uuid.UUID(me["id"])


def _row(hh, uid, key="k1", **over):
    data = dict(household_id=hh, kind="test_ping", subject_id=uuid.uuid4(), channel="email", user_id=uid,
                dedupe_key=key, send_at=datetime.now(UTC))
    data.update(over)
    return Notification(**data)


async def _household_of(client, sys_sessions, user_id):
    from app.models.household import HouseholdMember

    async with sys_sessions() as s:
        return (await s.execute(select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id))).scalar_one()


async def test_an_organisation_sees_only_its_own_notifications(env):
    client, sys_sessions, _ = env
    _, a_user = await _org(client)
    _, b_user = await _org(client)
    a = await _household_of(client, sys_sessions, a_user)
    b = await _household_of(client, sys_sessions, b_user)
    s = await scoped_session(a, a_user)
    try:
        s.add(_row(a, a_user))
        await s.commit()
    finally:
        await s.close()
    s = await scoped_session(b, b_user)
    try:
        assert (await s.execute(select(Notification))).scalars().all() == []
    finally:
        await s.close()
    s = await scoped_session(a, a_user)
    try:
        assert len((await s.execute(select(Notification))).scalars().all()) == 1
    finally:
        await s.close()


async def test_a_duplicate_key_is_refused(env):
    client, sys_sessions, _ = env
    _, uid = await _org(client)
    hh = await _household_of(client, sys_sessions, uid)
    s = await scoped_session(hh, uid)
    try:
        s.add(_row(hh, uid, "same"))
        await s.commit()
    finally:
        await s.close()
    s = await scoped_session(hh, uid)  # the organisation context lasts one transaction
    try:
        s.add(_row(hh, uid, "same"))
        with pytest.raises(IntegrityError):
            await s.commit()
    finally:
        await s.close()


async def test_unknown_status_is_refused(env):
    client, sys_sessions, _ = env
    _, uid = await _org(client)
    hh = await _household_of(client, sys_sessions, uid)
    s = await scoped_session(hh, uid)
    try:
        s.add(_row(hh, uid, status="done"))
        with pytest.raises(IntegrityError):
            await s.commit()
    finally:
        await s.close()


async def test_new_person_settings_default_on(env):
    client, sys_sessions, _ = env
    _, uid = await _org(client)
    async with sys_sessions() as s:
        user = (await s.execute(select(AppUser).where(AppUser.id == uid))).scalar_one()
        assert user.todo_alert_email is True and user.todo_alert_whatsapp is True
        assert user.whatsapp_number is None and user.whatsapp_opt_in_at is None
