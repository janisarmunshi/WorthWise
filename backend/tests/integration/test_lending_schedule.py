"""Money lent: the automatic email schedule to borrowers (each stage once, in the lender's morning).

The lender's zone is Asia/Kolkata (UTC+05:30); every run gets an explicit UTC ``now``.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.api.v1 import lendings as lendings_api
from app.models.lending import Lending, LendingReminder
from app.models.user import AppUser
from app.services import lending_reminders as lr
from app.services import mailer
from tests.integration.helpers import API, TEST_DB_URL, book, make_org
from tests.integration.test_lendings import _entry, _lend

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

IST = timedelta(hours=5, minutes=30)
DUE = date(2026, 12, 20)


def at(d: date, hour: int, minute: int = 0) -> datetime:
    """A local (Asia/Kolkata) wall-clock time as the UTC instant the timer is given."""
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=UTC) - IST


def _recorder(sent: list[dict]):
    async def deliver(to, subject, body, **kw):
        sent.append({"to": to, "subject": subject, "body": body, **kw})
    return deliver


@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []
    monkeypatch.setattr(mailer, "deliver", _recorder(sent))

    def no_background_send(*a, **k):
        raise AssertionError("borrower mail must go through mailer.deliver")

    monkeypatch.setattr(mailer, "send", no_background_send)
    return sent


async def _auto_loan(client, sys_sessions, due: date = DUE, tz: str | None = "Asia/Kolkata", **extra):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, due_on=due.isoformat(), contact_email="ravi@example.com", reminder_mode="auto", **extra)
    async with sys_sessions() as s:
        created_by = (await s.execute(select(Lending.created_by).where(Lending.id == uuid.UUID(ln["id"])))).scalar_one()
        await s.execute(update(AppUser).where(AppUser.id == created_by).values(time_zone=tz))
        email = (await s.execute(select(AppUser.email).where(AppUser.id == created_by))).scalar_one()
        await s.commit()
    return own, b, ln, email


async def _rows(sys_sessions, lid: str) -> list[LendingReminder]:
    async with sys_sessions() as s:
        return list((await s.execute(
            select(LendingReminder).where(LendingReminder.lending_id == uuid.UUID(lid), LendingReminder.how == "auto")
            .order_by(LendingReminder.created_at, LendingReminder.id)
        )).scalars())


def _stages(rows) -> list[tuple]:
    return [(r.stage, r.overdue_number, r.for_due_on, r.status) for r in rows]


async def _next_on(client, own, lid: str):
    detail = (await client.get(f"{API}/lendings/{lid}", headers=own)).json()
    listed = next(x for x in (await client.get(f"{API}/lendings", headers=own)).json() if x["id"] == lid)
    assert listed["next_reminder_on"] == detail["next_reminder_on"]
    return detail["next_reminder_on"]


async def test_each_stage_once_with_headers(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    own, _, ln, owner_email = await _auto_loan(client, sys_sessions)
    monkeypatch.setattr(lendings_api, "_today", lambda: date(2026, 12, 15))
    assert await _next_on(client, own, ln["id"]) == "2026-12-17"

    before = date(2026, 12, 17)
    assert await lr.run_lending_reminders(at(before, 9, 30)) == 1
    assert len(mails) == 1
    m = mails[0]
    assert m["to"] == "ravi@example.com" and m["reply_to"] == owner_email
    assert m["from_name"].endswith(" via WorthWise")
    link = lr.borrower_link(uuid.UUID(ln["id"]), 0)
    assert f"\n--\nStop these reminders: {link}\nSent by WorthWise for " in m["body"]
    assert m["body"].endswith(f"Sent by WorthWise for {m['from_name'].removesuffix(' via WorthWise')}")
    assert "is due on 20 Dec 2026" in m["body"]

    assert await lr.run_lending_reminders(at(before, 18)) == 0
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("before", None, DUE, "sent")]

    monkeypatch.setattr(lendings_api, "_today", lambda: before)
    assert await _next_on(client, own, ln["id"]) == "2026-12-20"
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"reminder_mode": "manual"}, headers=own)
    assert r.status_code == 200 and r.json()["next_reminder_on"] is None


async def test_not_before_nine_local(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await lr.run_lending_reminders(at(DUE, 8, 59)) == 0
    assert mails == []
    assert await lr.run_lending_reminders(at(DUE, 9, 0)) == 1  # 03:30 UTC: the lender's zone decides
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("due", None, DUE, "sent")]


async def test_no_burst_after_downtime(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await lr.run_lending_reminders(at(DUE + timedelta(days=16), 10)) == 1
    assert await lr.run_lending_reminders(at(DUE + timedelta(days=17), 10)) == 0
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("overdue", 2, DUE, "sent")]


async def test_cap_of_six(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await lr.run_lending_reminders(at(DUE + timedelta(days=49), 10)) == 0
    assert mails == [] and await _rows(sys_sessions, ln["id"]) == []


async def test_stops_when_settled_or_borrower_stops(env, mails):
    client, sys_sessions, _ = env
    own, b, settled, _ = await _auto_loan(client, sys_sessions)
    r = await _entry(client, own, settled["id"], kind="repay", on="2026-12-01", principal="1000", pay_account_id=b["cash"])
    assert r.status_code == 201, r.text
    assert r.json()["next_reminder_on"] is None
    _, _, stopped, _ = await _auto_loan(client, sys_sessions)
    r = await client.post(f"{API}/borrower/{lr.borrower_token(uuid.UUID(stopped['id']), 0)}/stop")
    assert r.status_code == 200, r.text
    assert await lr.run_lending_reminders(at(DUE, 10)) == 0
    assert mails == []
    assert await _rows(sys_sessions, settled["id"]) == [] and await _rows(sys_sessions, stopped["id"]) == []


async def test_new_due_date_starts_fresh_stages(env, mails):
    """Review Focus 3: a moved due date starts its own stages, keeps the old history, and never bursts."""
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await lr.run_lending_reminders(at(DUE, 9, 30)) == 1

    later = DUE + timedelta(days=10)
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"due_on": later.isoformat()}, headers=own)
    assert r.status_code == 200, r.text
    assert await lr.run_lending_reminders(at(later, 9, 30)) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("due", None, DUE, "sent"), ("due", None, later, "sent")]

    run_day = date(2027, 1, 5)
    past = run_day - timedelta(days=30)
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"due_on": past.isoformat()}, headers=own)
    assert r.status_code == 200, r.text
    assert await lr.run_lending_reminders(at(run_day, 9, 30)) == 1
    assert await lr.run_lending_reminders(at(run_day, 9, 45)) == 0
    assert len(mails) == 3
    assert "was due on 6 Dec 2026" in mails[-1]["body"]
    assert _stages(await _rows(sys_sessions, ln["id"])) == [
        ("due", None, DUE, "sent"), ("due", None, later, "sent"), ("overdue", 4, past, "sent"),
    ]


async def test_failed_send_retries_same_day_only(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)

    async def broken(to, subject, body, **kw):
        raise OSError("smtp server is down " + "x" * 400)

    monkeypatch.setattr(mailer, "deliver", broken)
    assert await lr.run_lending_reminders(at(DUE, 9, 30)) == 0
    rows = await _rows(sys_sessions, ln["id"])
    assert _stages(rows) == [("due", None, DUE, "failed")]
    assert rows[0].error.startswith("smtp server is down") and len(rows[0].error) == 300

    monkeypatch.setattr(mailer, "deliver", _recorder(mails))
    assert await lr.run_lending_reminders(at(DUE, 13)) == 1  # same local day: tried again, in place
    rows = await _rows(sys_sessions, ln["id"])
    assert _stages(rows) == [("due", None, DUE, "sent")] and rows[0].error is None
    assert len(mails) == 1

    # a failure is not retried on a later day, even while its stage is still current
    week = DUE + timedelta(days=7)
    monkeypatch.setattr(mailer, "deliver", broken)
    assert await lr.run_lending_reminders(at(week, 9, 30)) == 0
    monkeypatch.setattr(mailer, "deliver", _recorder(mails))
    assert await lr.run_lending_reminders(at(week + timedelta(days=1), 9, 30)) == 0
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("due", None, DUE, "sent"), ("overdue", 1, DUE, "failed")]


async def test_two_runs_at_once_send_once(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    now = at(DUE, 9, 30)
    assert await lr.run_lending_reminders(now) == 1
    # a second run that planned before the first one wrote its row: only the unique index stops it
    monkeypatch.setattr(lr, "_existing", lambda *a, **k: _none())

    def unexpected(*a, **k):
        raise AssertionError("the duplicate must be skipped quietly, not fail")

    monkeypatch.setattr(lr.log, "exception", unexpected)
    assert await lr.run_lending_reminders(now) == 0
    got = await asyncio.gather(lr.run_lending_reminders(now), lr.run_lending_reminders(now))
    assert got == [0, 0]
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("due", None, DUE, "sent")]


async def _none():
    return None


async def test_stop_between_plan_and_claim_sends_nothing(env, mails, monkeypatch):
    """The borrower stops (or the owner switches off) after the timer read the loan: nothing goes out."""
    client, sys_sessions, _ = env
    _, _, stopped, _ = await _auto_loan(client, sys_sessions)
    _, _, manual, _ = await _auto_loan(client, sys_sessions)
    real_plan = lr._plan

    async def plan_then_change(now):
        plan = await real_plan(now)
        assert {str(d.lending_id) for d in plan} == {stopped["id"], manual["id"]}
        async with sys_sessions() as s:
            await s.execute(update(Lending).where(Lending.id == uuid.UUID(stopped["id"])).values(stopped_at=now))
            await s.execute(update(Lending).where(Lending.id == uuid.UUID(manual["id"])).values(reminder_mode="manual"))
            await s.commit()
        return plan

    monkeypatch.setattr(lr, "_plan", plan_then_change)
    assert await lr.run_lending_reminders(at(DUE, 9, 30)) == 0
    assert mails == []
    assert await _rows(sys_sessions, stopped["id"]) == [] and await _rows(sys_sessions, manual["id"]) == []


async def test_lender_without_a_zone_uses_utc(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions, tz=None)

    def utc(h, m=0):
        return datetime(DUE.year, DUE.month, DUE.day, h, m, tzinfo=UTC)

    assert await lr.run_lending_reminders(utc(8, 59)) == 0
    assert await lr.run_lending_reminders(utc(9, 0)) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("due", None, DUE, "sent")]
