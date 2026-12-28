"""The notification sender: never twice, temporary errors tried again, no message text kept."""
from __future__ import annotations

import asyncio
import smtplib
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.models.household import Household, HouseholdMember
from app.models.notification import Notification
from app.services import mailer, notifications
from app.services.nominees import scoped_session
from app.services.notifications import EMAIL, Kind, Outgoing, purge_old, queue, send_due
from tests.integration.helpers import API, make_org

NOW = datetime(2027, 3, 9, 9, 0, tzinfo=UTC)


class Script:
    """What the test kind's prepare returns and what delivering does."""

    def __init__(self):
        self.prepare = "send"  # "send", "none", "raise"
        self.fail_with: BaseException | None = None
        self.tries: list[tuple[str, str, str]] = []


@pytest.fixture
def script(monkeypatch):
    sc = Script()

    async def produce(now):
        return 0

    async def prepare(session, row, now):
        if sc.prepare == "none":
            return None
        if sc.prepare == "raise":
            raise ValueError("render failed SECRET")
        return Outgoing(EMAIL, "a@example.test", "Subject", "Body SECRET")

    async def deliver(to, subject, body, *, reply_to=None, from_name=None):
        sc.tries.append((to, subject, body))
        if sc.fail_with is not None:
            raise sc.fail_with

    monkeypatch.setitem(notifications.KINDS, "test_ping", Kind("test_ping", produce, prepare))
    monkeypatch.setattr(mailer, "deliver", deliver)
    return sc


async def _world(client, sys_sessions):
    h, _org = await make_org(client)
    uid = uuid.UUID((await client.get(f"{API}/me", headers=h)).json()["id"])
    async with sys_sessions() as s:
        hh = (await s.execute(select(HouseholdMember.household_id).where(HouseholdMember.user_id == uid))).scalar_one()
    return hh, uid


async def _queue(hh, uid, key="k1", send_at=NOW, **extra) -> None:
    s = await scoped_session(hh, uid)
    try:
        added = await queue(s, household_id=hh, kind="test_ping", subject_id=uuid.uuid4(), channel=EMAIL,
                            dedupe_key=key, send_at=send_at, user_id=uid, **extra)
        await s.commit()
        return added
    finally:
        await s.close()


async def _rows(sys_sessions) -> list[Notification]:
    async with sys_sessions() as s:
        return list((await s.execute(select(Notification).order_by(Notification.created_at))).scalars())


async def _set(sys_sessions, **values) -> None:
    async with sys_sessions() as s:
        await s.execute(update(Notification).values(**values))
        await s.commit()


async def test_queuing_the_same_key_twice_keeps_one_row(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    assert await _queue(hh, uid) is True
    assert await _queue(hh, uid) is False
    assert len(await _rows(sys_sessions)) == 1


async def test_a_due_row_is_sent_once_and_marked_sent(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    assert await send_due(NOW) == 1
    assert await send_due(NOW) == 0
    assert len(script.tries) == 1
    [row] = await _rows(sys_sessions)
    assert (row.status, row.attempts, row.to_address) == ("sent", 1, "a@example.test")
    assert row.sent_at is not None and row.last_error is None


async def test_a_row_is_not_sent_before_its_time(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid, send_at=NOW + timedelta(minutes=1))
    assert await send_due(NOW) == 0
    assert script.tries == [] and (await _rows(sys_sessions))[0].status == "queued"


async def test_two_runs_at_once_send_once(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    await asyncio.gather(send_due(NOW), send_due(NOW))
    assert len(script.tries) == 1


async def test_not_wanted_any_more_is_cancelled(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    script.prepare = "none"
    assert await send_due(NOW) == 0
    assert script.tries == [] and (await _rows(sys_sessions))[0].status == "cancelled"


async def test_a_failure_while_preparing_fails_the_row(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    script.prepare = "raise"
    await send_due(NOW)
    [row] = await _rows(sys_sessions)
    assert (row.status, row.last_error) == ("failed", "ValueError") and script.tries == []


async def test_a_temporary_error_is_tried_three_times(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    script.fail_with = TimeoutError()
    for _ in range(4):
        await send_due(NOW)
    [row] = await _rows(sys_sessions)
    assert len(script.tries) == 3
    assert (row.status, row.attempts, row.last_error) == ("failed", 3, "TimeoutError")


async def test_a_permanent_error_fails_at_once(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    script.fail_with = smtplib.SMTPRecipientsRefused({"a@example.test": (550, b"no")})
    await send_due(NOW)
    await send_due(NOW)
    [row] = await _rows(sys_sessions)
    assert len(script.tries) == 1 and (row.status, row.attempts) == ("failed", 1)


async def test_a_row_left_sending_is_never_sent_again(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    await _set(sys_sessions, status="sending", attempts=1)
    assert await send_due(NOW) == 0
    assert script.tries == []


async def test_last_error_never_holds_the_message(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    script.fail_with = ValueError("Body SECRET")
    await send_due(NOW)
    [row] = await _rows(sys_sessions)
    assert row.last_error == "ValueError"


async def test_a_closed_organisation_is_cancelled(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    await _queue(hh, uid)
    async with sys_sessions() as s:
        await s.execute(update(Household).where(Household.id == hh).values(is_active=False))
        await s.commit()
    assert await send_due(NOW) == 0
    assert script.tries == [] and (await _rows(sys_sessions))[0].status == "cancelled"


async def test_finished_rows_are_purged_after_13_months_only(env, script):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    for key in ("old-sent", "recent-sent", "old-queued", "old-sending"):
        await _queue(hh, uid, key=key)
    async with sys_sessions() as s:
        for key, status, days in (("old-sent", "sent", 398), ("recent-sent", "sent", 300), ("old-queued", "queued", 500), ("old-sending", "sending", 398)):
            await s.execute(update(Notification).where(Notification.dedupe_key == key)
                            .values(status=status, created_at=NOW - timedelta(days=days)))
        await s.commit()
    assert await purge_old(NOW) == 2  # a send left unconfirmed by a crash is not kept longer either
    assert {r.dedupe_key for r in await _rows(sys_sessions)} == {"recent-sent", "old-queued"}


async def _queue_kind(hh, uid, kind, key, send_at) -> None:
    s = await scoped_session(hh, uid)
    try:
        await queue(s, household_id=hh, kind=kind, subject_id=uuid.uuid4(), channel=EMAIL,
                    dedupe_key=key, send_at=send_at, user_id=uid)
        await s.commit()
    finally:
        await s.close()


def _ranked(monkeypatch, script, **ranks) -> None:
    ping = notifications.KINDS["test_ping"]
    for name, rank in ranks.items():
        monkeypatch.setitem(notifications.KINDS, name, Kind(name, ping.produce, ping.prepare, rank=rank))


async def _status(sys_sessions) -> dict[str, str]:
    return {r.dedupe_key: r.status for r in await _rows(sys_sessions)}


async def test_higher_rank_goes_first_when_more_is_due_than_one_batch(env, script, monkeypatch):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    _ranked(monkeypatch, script, test_low=3, test_high=1)
    monkeypatch.setattr(notifications, "BATCH", 2)
    await _queue_kind(hh, uid, "test_low", "low1", NOW - timedelta(hours=2))
    await _queue_kind(hh, uid, "test_low", "low2", NOW - timedelta(hours=1))
    await _queue_kind(hh, uid, "test_high", "high", NOW)
    assert await send_due(NOW) == 2
    st = await _status(sys_sessions)
    assert st["high"] == "sent"
    assert sorted([st["low1"], st["low2"]]) == ["queued", "sent"]
    assert st["low1"] == "sent"  # within a rank, oldest first


async def test_unknown_kind_goes_last(env, script, monkeypatch):
    client, sys_sessions, _ = env
    hh, uid = await _world(client, sys_sessions)
    _ranked(monkeypatch, script, test_low=3)
    monkeypatch.setattr(notifications, "BATCH", 1)
    await _queue_kind(hh, uid, "test_gone", "gone", NOW - timedelta(hours=2))
    await _queue_kind(hh, uid, "test_low", "low", NOW)
    await send_due(NOW)
    st = await _status(sys_sessions)
    assert st["low"] == "sent" and st["gone"] == "queued"
