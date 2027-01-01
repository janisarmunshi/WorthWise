"""Notification centre tables: in-app queue rows, announcements and per-person read records."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.announcement import Announcement, AnnouncementRead
from app.models.notification import Notification
from app.models.user import AppUser
from app.services.nominees import scoped_session
from tests.integration.helpers import API, make_org


async def _me(client):
    h, org = await make_org(client)
    me = (await client.get(f"{API}/me", headers=h)).json()
    return h, uuid.UUID(me["id"])


async def _household_of(sys_sessions, user_id):
    from app.models.household import HouseholdMember

    async with sys_sessions() as s:
        return (await s.execute(select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id))).scalar_one()


def _row(hh, uid, channel):
    return Notification(household_id=hh, kind="test_ping", subject_id=uuid.uuid4(), channel=channel, user_id=uid,
                        dedupe_key=f"k-{uuid.uuid4()}", send_at=datetime.now(UTC))


def _announcement(**over):
    data = dict(id=uuid.uuid4(), kind="service", title="Planned maintenance", body="Down 22:00-23:00 IST.",
                show_from=datetime.now(UTC), published_at=datetime.now(UTC))
    data.update(over)
    return Announcement(**data)


async def test_inapp_channel_allowed(env):
    client, sys_sessions, _ = env
    _, uid = await _me(client)
    hh = await _household_of(sys_sessions, uid)
    s = await scoped_session(hh, uid)
    try:
        s.add(_row(hh, uid, "inapp"))
        await s.flush()
        row = (await s.execute(select(Notification))).scalar_one()
        assert row.channel == "inapp" and row.read_at is None
        await s.commit()
    finally:
        await s.close()


async def test_unknown_channel_rejected(env):
    client, sys_sessions, _ = env
    _, uid = await _me(client)
    hh = await _household_of(sys_sessions, uid)
    s = await scoped_session(hh, uid)
    try:
        s.add(_row(hh, uid, "sms"))
        with pytest.raises(IntegrityError):
            await s.commit()
    finally:
        await s.close()


async def test_user_flags_default_true(env):
    client, sys_sessions, _ = env
    _, uid = await _me(client)
    async with sys_sessions() as s:
        user = (await s.execute(select(AppUser).where(AppUser.id == uid))).scalar_one()
    assert user.todo_alert_inapp is True
    assert user.subscription_alert_inapp is True
    assert user.promo_off_at is None


async def test_announcement_read_is_per_user(env):
    client, sys_sessions, _ = env
    _, a = await _me(client)
    _, b = await _me(client)
    ann = _announcement()
    async with sys_sessions() as s:
        s.add(ann)
        await s.flush()
        s.add_all([AnnouncementRead(user_id=a, announcement_id=ann.id, read_at=datetime.now(UTC)),
                   AnnouncementRead(user_id=b, announcement_id=ann.id, read_at=datetime.now(UTC))])
        await s.commit()
    async with sys_sessions() as s:
        s.add(AnnouncementRead(user_id=a, announcement_id=ann.id, read_at=datetime.now(UTC)))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_announcement_needs_content_unless_withdrawn(env):
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        s.add(_announcement(kind=None, title=None, body=None))
        with pytest.raises(IntegrityError):
            await s.commit()
    async with sys_sessions() as s:
        s.add(_announcement(kind=None, title=None, body=None, show_from=None, published_at=None,
                            withdrawn_at=datetime.now(UTC)))
        await s.commit()


async def test_ww_app_can_select_announcement(env):
    _, sys_sessions, app_sessions = env
    async with sys_sessions() as s:
        s.add(_announcement())
        await s.commit()
    async with app_sessions() as s:  # runs as ww_app, no household GUCs set
        assert len((await s.execute(select(Announcement))).scalars().all()) == 1


async def test_forget_person_removes_read_records(env):
    from app.services.notifications import forget_person

    client, sys_sessions, _ = env
    _, uid = await _me(client)
    _, other = await _me(client)
    ann = _announcement()
    async with sys_sessions() as s:
        s.add(ann)
        await s.flush()
        s.add_all([AnnouncementRead(user_id=uid, announcement_id=ann.id, read_at=datetime.now(UTC)),
                   AnnouncementRead(user_id=other, announcement_id=ann.id, read_at=datetime.now(UTC))])
        await s.commit()
    await forget_person(uid)
    async with sys_sessions() as s:
        left = (await s.execute(select(AnnouncementRead.user_id))).scalars().all()
    assert left == [other]
