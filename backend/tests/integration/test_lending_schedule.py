"""Money lent: automatic reminders to borrowers, now sent by the reminder setup of the loan's account
(kind ``debt_reminder``, default levels: heads-up 3 days before and on the due day, Friendly from
1 day late every 7 days, Firmer from 15 every 5, Final from 30 every 3, at most 4).

The lender's zone is Asia/Kolkata (UTC+05:30); every run gets an explicit UTC ``now``.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.api.v1 import lendings as lendings_api
from app.models.debtor import Debtor
from app.models.lending import Lending, LendingReminder
from app.models.notification import Notification
from app.models.user import AppUser
from app.services import debt_reminders as dr
from app.services import lending_reminders as lr
from app.services import mailer
from app.services.notifications import run_notifications, send_due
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


async def run(now: datetime) -> int:
    """One timer round: queue what is due, then send it."""
    return await run_notifications(now)


async def _rows(sys_sessions, lid: str) -> list[SimpleNamespace]:
    """The loan's automatic reminders, as the queue holds them (under its setup's id); ``stage`` is
    the level and ``overdue_number`` the repeat number."""
    async with sys_sessions() as s:
        account = (await s.execute(select(Lending.account_id).where(Lending.id == uuid.UUID(lid)))).scalar_one()
        debtor = (await s.execute(select(Debtor.id).where(Debtor.account_id == account))).scalar_one()
        got = (await s.execute(
            select(Notification).where(Notification.kind == dr.KIND, Notification.subject_id == debtor)
            .order_by(Notification.send_at, Notification.id)
        )).scalars()
        return [SimpleNamespace(stage=n.stage, overdue_number=n.stage_number, for_due_on=n.for_date, status=n.status,
                                channel=n.channel, error=n.last_error, attempts=n.attempts) for n in got]


def _stages(rows) -> list[tuple]:
    return [(r.stage, r.overdue_number, r.for_due_on, r.status) for r in rows]


async def _next_on(client, own, lid: str):
    detail = (await client.get(f"{API}/lendings/{lid}", headers=own)).json()
    listed = next(x for x in (await client.get(f"{API}/lendings", headers=own)).json() if x["id"] == lid)
    assert listed["next_reminder_on"] == detail["next_reminder_on"]
    return detail["next_reminder_on"]


async def test_each_step_once_with_headers(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    own, _, ln, owner_email = await _auto_loan(client, sys_sessions)
    monkeypatch.setattr(lendings_api, "_today", lambda: date(2026, 12, 15))
    assert await _next_on(client, own, ln["id"]) == "2026-12-17"

    before = date(2026, 12, 17)
    assert await run(at(before, 9, 30)) == 1
    assert len(mails) == 1
    m = mails[0]
    assert m["to"] == "ravi@example.com" and m["reply_to"] == owner_email
    assert m["from_name"].endswith(" via CountPanda")
    link = lr.borrower_link(uuid.UUID(ln["id"]), 0)
    assert f"\n--\nStop these reminders: {link}\nAutomated message from countpanda.com, sent for " in m["body"]
    assert m["body"].endswith(f"Automated message from countpanda.com, sent for {m['from_name'].removesuffix(' via CountPanda')}")
    assert "is due on 20 Dec 2026" in m["body"]

    assert await run(at(before, 18)) == 0
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("0", 1, DUE, "sent")]

    monkeypatch.setattr(lendings_api, "_today", lambda: before)
    assert await _next_on(client, own, ln["id"]) == "2026-12-20"
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"reminder_mode": "manual"}, headers=own)
    assert r.status_code == 200 and r.json()["next_reminder_on"] is None


async def test_not_before_nine_local(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await run(at(DUE, 8, 59)) == 0
    assert mails == []
    assert await run(at(DUE, 9, 0)) == 1  # 03:30 UTC: the lender's zone decides
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("0", 1, DUE, "sent")]


async def test_no_burst_after_downtime(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await run(at(DUE + timedelta(days=16), 10)) == 1
    assert await run(at(DUE + timedelta(days=17), 10)) == 0
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("2", 1, DUE, "sent")]  # Firmer, once


async def test_stops_when_settled_or_borrower_stops(env, mails):
    client, sys_sessions, _ = env
    own, b, settled, _ = await _auto_loan(client, sys_sessions)
    r = await _entry(client, own, settled["id"], kind="repay", on="2026-12-01", principal="1000", pay_account_id=b["cash"])
    assert r.status_code == 201, r.text
    assert r.json()["next_reminder_on"] is None
    _, _, stopped, _ = await _auto_loan(client, sys_sessions)
    r = await client.post(f"{API}/borrower/{lr.borrower_token(uuid.UUID(stopped['id']), 0)}/stop")
    assert r.status_code == 200, r.text
    assert await run(at(DUE, 10)) == 0
    assert mails == []
    assert await _rows(sys_sessions, settled["id"]) == [] and await _rows(sys_sessions, stopped["id"]) == []


async def test_new_due_date_starts_fresh_stages(env, mails):
    """Review Focus 3: a moved due date starts its own stages, keeps the old history, and never bursts."""
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await run(at(DUE, 9, 30)) == 1

    later = DUE + timedelta(days=10)
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"due_on": later.isoformat()}, headers=own)
    assert r.status_code == 200, r.text
    assert await run(at(later, 9, 30)) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("0", 1, DUE, "sent"), ("0", 1, later, "sent")]

    run_day = date(2027, 1, 5)
    past = run_day - timedelta(days=30)
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"due_on": past.isoformat()}, headers=own)
    assert r.status_code == 200, r.text
    assert await run(at(run_day, 9, 30)) == 1
    assert await run(at(run_day, 9, 45)) == 0
    assert len(mails) == 3
    assert "outstanding since 6 Dec 2026" in mails[-1]["body"] and mails[-1]["subject"].startswith("Final reminder")
    assert _stages(await _rows(sys_sessions, ln["id"])) == [
        ("0", 1, DUE, "sent"), ("0", 1, later, "sent"), ("3", 1, past, "sent"),
    ]


async def test_a_temporary_failure_is_tried_again_at_later_runs(env, mails, monkeypatch):
    """Queue rule: a temporary error goes back to waiting and is tried at the next rounds (3 tries in all);
    the error kept is its kind only, never the message."""
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)

    async def broken(to, subject, body, **kw):
        raise OSError("smtp server is down " + "x" * 400)

    monkeypatch.setattr(mailer, "deliver", broken)
    assert await run(at(DUE, 9, 30)) == 0
    rows = await _rows(sys_sessions, ln["id"])
    assert _stages(rows) == [("0", 1, DUE, "queued")]
    assert rows[0].error == "OSError" and rows[0].attempts == 1

    monkeypatch.setattr(mailer, "deliver", _recorder(mails))
    assert await run(at(DUE, 9, 45)) == 1  # the next round, same row
    rows = await _rows(sys_sessions, ln["id"])
    assert _stages(rows) == [("0", 1, DUE, "sent")] and rows[0].attempts == 2
    assert len(mails) == 1


async def test_a_failure_left_over_to_the_next_day_is_dropped(env, mails, monkeypatch):
    """A due-day heads-up still waiting the next day is not sent: the loan is late now, its level is
    Friendly, so the heads-up is no longer today's step."""
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)

    async def broken(to, subject, body, **kw):
        raise OSError("down")

    monkeypatch.setattr(mailer, "deliver", broken)
    assert await run(at(DUE, 9, 30)) == 0
    monkeypatch.setattr(mailer, "deliver", _recorder(mails))
    assert await send_due(at(DUE + timedelta(days=1), 9, 30)) == 0
    assert mails == []
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("0", 1, DUE, "cancelled")]


async def test_a_stage_is_sent_once_across_two_runs_at_once(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    now = at(DUE, 9, 30)
    got = await asyncio.gather(run(now), run(now))
    assert sorted(got) == [0, 1]
    assert await run(now) == 0
    assert len(mails) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("0", 1, DUE, "sent")]


async def test_stop_between_queue_and_send_sends_nothing(env, mails):
    """The borrower stops (or the owner switches off) after the reminder was queued: nothing goes out."""
    client, sys_sessions, _ = env
    _, _, stopped, _ = await _auto_loan(client, sys_sessions)
    _, _, manual, _ = await _auto_loan(client, sys_sessions)
    now = at(DUE, 9, 30)
    assert await dr.produce(now) == 2
    await _set(sys_sessions, stopped["id"], stops={"ravi@example.com": now.isoformat()})
    await _set(sys_sessions, manual["id"], reminder_mode="manual")
    assert await send_due(now) == 0
    assert mails == []
    assert [r.status for r in await _rows(sys_sessions, stopped["id"])] == ["cancelled"]
    assert [r.status for r in await _rows(sys_sessions, manual["id"])] == ["cancelled"]


async def test_lender_without_a_zone_uses_utc(env, mails):
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions, tz=None)

    def utc(h, m=0):
        return datetime(DUE.year, DUE.month, DUE.day, h, m, tzinfo=UTC)

    assert await run(utc(8, 59)) == 0
    assert await run(utc(9, 0)) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("0", 1, DUE, "sent")]


# --- the automatic WhatsApp sender (behind settings.whatsapp_enabled) -------------------------

from app.core.config import settings  # noqa: E402
from app.services import whatsapp  # noqa: E402

PHONE = "+442079460958"


def _switch_on(monkeypatch):
    """Automatic WhatsApp switched on and fully configured (the templates are fixed: debt_level_{n})."""
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "whatsapp_token", "tok")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "12345")


@pytest.fixture
def wa_calls(monkeypatch):
    calls: list[tuple[str, list[str]]] = []

    async def send_template(to, params, template=None):
        assert template == "debt_level_0"
        calls.append((to, params))

    monkeypatch.setattr(whatsapp, "send_template", send_template)
    return calls


# the loan's contacts, stops and switch live on its account's reminder setup
_ON_SETUP = {"contact_email": "email", "contact_phone": "phone", "whatsapp_consent_at": "whatsapp_consent_at", "stops": "stops"}


async def _set(sys_sessions, lid: str, **values):
    """Change a loan behind the API's back; a contact (or reminder_mode) goes to its setup, as the API keeps them."""
    setup = {_ON_SETUP[k]: values.pop(k) for k in list(values) if k in _ON_SETUP}
    if "reminder_mode" in values:
        mode = values.pop("reminder_mode")
        setup["enabled"] = mode == "auto"
        values["reminder_mode"] = "manual" if mode == "auto" else mode
    async with sys_sessions() as s:
        account = (await s.execute(select(Lending.account_id).where(Lending.id == uuid.UUID(lid)))).scalar_one()
        if values:
            await s.execute(update(Lending).where(Lending.id == uuid.UUID(lid)).values(**values))
        if setup:
            await s.execute(update(Debtor).where(Debtor.account_id == account).values(**setup))
        await s.commit()


async def _wa_loan(client, sys_sessions, consent=True, phone=PHONE, **kw):
    own, b, ln, email = await _auto_loan(client, sys_sessions, **kw)
    await _set(sys_sessions, ln["id"], contact_phone=phone, whatsapp_consent_at=datetime.now(UTC) if consent else None)
    return own, b, ln, email


def _by_channel(rows):
    return sorted((r.channel, r.stage, r.status) for r in rows)


async def test_no_whatsapp_while_switched_off(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    monkeypatch.setattr(settings, "whatsapp_enabled", False)
    _, _, ln, _ = await _wa_loan(client, sys_sessions)
    assert await run(at(DUE, 9, 30)) == 1  # the email only
    assert wa_calls == [] and len(mails) == 1
    assert [r.channel for r in await _rows(sys_sessions, ln["id"])] == ["email"]
    # a loan with no email but an agreed WhatsApp is no candidate while the switch is off
    await _set(sys_sessions, ln["id"], contact_email=None)
    assert await run(at(DUE + timedelta(days=7), 9, 30)) == 0
    assert wa_calls == []


async def test_whatsapp_when_on_and_agreed(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _switch_on(monkeypatch)
    _, _, ln, _ = await _wa_loan(client, sys_sessions)
    assert await run(at(DUE, 9, 30)) == 2
    assert len(mails) == 1 and len(wa_calls) == 1
    to, params = wa_calls[0]
    assert to == "+442079460958"  # the sender strips the plus itself
    assert params[0] == "Ravi" and params[1] == "1,000.00 USD" and params[2] == "20 Dec 2026"
    assert params[3] == mails[0]["from_name"].removesuffix(" via CountPanda") and len(params) == 4
    assert _by_channel(await _rows(sys_sessions, ln["id"])) == [("email", "0", "sent"), ("whatsapp", "0", "sent")]
    assert await run(at(DUE, 18)) == 0  # once per step and channel
    assert len(wa_calls) == 1 and len(mails) == 1


async def test_whatsapp_only_loan_is_a_candidate(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _switch_on(monkeypatch)
    _, _, ln, _ = await _wa_loan(client, sys_sessions)
    await _set(sys_sessions, ln["id"], contact_email=None)
    assert await run(at(DUE, 9, 30)) == 1
    assert mails == [] and len(wa_calls) == 1
    assert _by_channel(await _rows(sys_sessions, ln["id"])) == [("whatsapp", "0", "sent")]


async def test_whatsapp_needs_consent(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _switch_on(monkeypatch)
    _, _, no_consent, _ = await _wa_loan(client, sys_sessions, consent=False)
    _, _, no_phone, _ = await _wa_loan(client, sys_sessions, phone=None)
    assert await run(at(DUE, 9, 30)) == 2  # two emails, no WhatsApp
    assert wa_calls == [] and len(mails) == 2
    await _set(sys_sessions, no_consent["id"], contact_email=None)
    await _set(sys_sessions, no_phone["id"], contact_email=None)
    assert await run(at(DUE + timedelta(days=7), 9, 30)) == 0
    assert wa_calls == []


async def test_whatsapp_failure_is_recorded_and_email_still_goes(env, mails, monkeypatch):
    """A permanent WhatsApp error fails that row at once (its kind kept, never the token or text); the email goes."""
    client, sys_sessions, _ = env
    _switch_on(monkeypatch)
    monkeypatch.setattr(settings, "whatsapp_token", "SECRET-TOKEN")
    _, _, ln, _ = await _wa_loan(client, sys_sessions)

    async def broken(to, params, template=None):
        raise RuntimeError("graph said no SECRET-TOKEN " + "x" * 400)

    monkeypatch.setattr(whatsapp, "send_template", broken)
    assert await run(at(DUE, 9, 30)) == 1
    assert len(mails) == 1
    rows = await _rows(sys_sessions, ln["id"])
    assert _by_channel(rows) == [("email", "0", "sent"), ("whatsapp", "0", "failed")]
    wa = next(r for r in rows if r.channel == "whatsapp")
    assert wa.error == "RuntimeError"


async def test_whatsapp_network_error_is_tried_again(env, mails, monkeypatch):
    import httpx

    client, sys_sessions, _ = env
    _switch_on(monkeypatch)
    _, _, ln, _ = await _wa_loan(client, sys_sessions)

    async def down(to, params, template=None):
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(whatsapp, "send_template", down)
    assert await run(at(DUE, 9, 30)) == 1  # the email
    calls: list = []

    async def ok(to, params, template=None):
        calls.append((to, template))

    monkeypatch.setattr(whatsapp, "send_template", ok)
    assert await run(at(DUE, 9, 45)) == 1
    assert calls == [("+442079460958", "debt_level_0")] and len(mails) == 1
    assert _by_channel(await _rows(sys_sessions, ln["id"])) == [("email", "0", "sent"), ("whatsapp", "0", "sent")]


async def test_whatsapp_withdrawn_after_queuing_sends_nothing(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _switch_on(monkeypatch)
    _, _, ln, _ = await _wa_loan(client, sys_sessions)
    now = at(DUE, 9, 30)
    assert await dr.produce(now) == 2
    await _set(sys_sessions, ln["id"], whatsapp_consent_at=None)
    assert await send_due(now) == 1
    assert wa_calls == [] and len(mails) == 1
    assert _by_channel(await _rows(sys_sessions, ln["id"])) == [("email", "0", "sent"), ("whatsapp", "0", "cancelled")]


async def test_send_template_request_body(monkeypatch):
    import httpx

    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={"messages": [{"id": "x"}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(whatsapp.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(settings, "whatsapp_token", "tok")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "12345")
    monkeypatch.setattr(settings, "whatsapp_template", "money_reminder")
    await whatsapp.send_template("+442079460958", ["Ravi", "1,000.00 USD", "20 Dec 2026", "Asha"])
    assert seen["url"] == "https://graph.facebook.com/v20.0/12345/messages" and seen["auth"] == "Bearer tok"
    assert seen["body"] == {
        "messaging_product": "whatsapp", "to": "442079460958", "type": "template",
        "template": {"name": "money_reminder", "language": {"code": "en"}, "components": [
            {"type": "body", "parameters": [{"type": "text", "text": p} for p in ["Ravi", "1,000.00 USD", "20 Dec 2026", "Asha"]]}]},
    }

    monkeypatch.setattr(whatsapp.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": "bad"})), **kw))
    with pytest.raises(httpx.HTTPStatusError) as ei:
        await whatsapp.send_template("+442079460958", ["a", "b", "c", "d"])
    assert "tok" not in str(ei.value)


# --- final review fixes ------------------------------------------------------------------------


async def test_stop_comes_back_with_the_old_address(env, mails):
    """F1: stop on A, change to B (reminders go to B), change back to A: stopped again, nothing sent."""
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    lid = ln["id"]
    r = await client.post(f"{API}/borrower/{lr.borrower_token(uuid.UUID(lid), 0)}/stop")
    assert r.status_code == 200 and r.json()["stopped"] is True
    r = await client.patch(f"{API}/lendings/{lid}", json={"contact_email": "other@example.com"}, headers=own)
    assert r.status_code == 200 and r.json()["stopped"] is False and r.json()["stopped_on"] is None
    assert await run(at(DUE - timedelta(days=3), 9, 30)) == 1
    assert mails[-1]["to"] == "other@example.com"
    r = await client.patch(f"{API}/lendings/{lid}", json={"contact_email": "ravi@example.com"}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["stopped"] is True and r.json()["stopped_on"] is not None and r.json()["next_reminder_on"] is None
    assert await run(at(DUE, 9, 30)) == 0
    assert len(mails) == 1
    got = (await client.get(f"{API}/borrower/{lr.borrower_token(uuid.UUID(lid), 2)}")).json()
    assert got["stopped"] is True  # link version bumped on each address change


async def test_moved_due_date_sends_nothing_more_the_same_day(env, mails):
    """F2: one automatic email a day per loan, even when the due date moves under a sent step."""
    client, sys_sessions, _ = env
    first = date(2026, 11, 1)
    own, _, ln, _ = await _auto_loan(client, sys_sessions, due=first)
    day = date(2026, 11, 15)  # 14 days late on 1 Nov: Friendly
    assert await run(at(day, 9, 30)) == 1
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"due_on": "2026-11-03"}, headers=own)
    assert r.status_code == 200, r.text
    assert await run(at(day, 11)) == 0  # Friendly for 3 Nov waits
    assert len(mails) == 1
    assert await run(at(date(2026, 11, 22), 9, 30)) == 1  # 19 days late on 3 Nov: Firmer goes
    assert _stages(await _rows(sys_sessions, ln["id"])) == [
        ("1", 1, first, "sent"), ("2", 1, date(2026, 11, 3), "sent"),
    ]


async def test_lender_who_left_is_replaced_by_the_first_owner(env, mails):
    """F4: the creator's membership is no longer active: the first owner is named everywhere."""
    from app.models.household import HouseholdMember
    from tests.integration.helpers import auth, dev

    client, sys_sessions, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    second = auth(dev(f"second-{org.hex[:6]}", org, "owner"))
    assert (await client.get(f"{API}/me", headers=second)).status_code == 200
    ln = await _lend(client, second, b, due_on=DUE.isoformat(), contact_email="ravi@example.com", reminder_mode="auto")
    async with sys_sessions() as s:
        row = (await s.execute(select(Lending).where(Lending.id == uuid.UUID(ln["id"])))).scalar_one()
        await s.execute(update(HouseholdMember).where(HouseholdMember.user_id == row.created_by,
                                                      HouseholdMember.household_id == row.household_id).values(status="suspended"))
        first = (await s.execute(select(AppUser).where(AppUser.email == f"own-{org.hex[:8]}@example.com"))).scalar_one()
        await s.commit()
    first_name = (first.display_name or "").strip() or first.email
    assert await run(datetime(DUE.year, DUE.month, DUE.day, 10, tzinfo=UTC)) == 1  # first owner: UTC
    m = mails[0]
    assert m["reply_to"] == first.email and m["from_name"] == f"{first_name} via CountPanda"
    assert m["body"].endswith(f"Automated message from countpanda.com, sent for {first_name}")
    got = (await client.get(f"{API}/borrower/{lr.borrower_token(uuid.UUID(ln['id']), 0)}")).json()
    assert got["lender"] == first_name


async def test_daily_cap_per_organization(env, mails, monkeypatch):
    """F6: at the cap the rest of the organization's loans wait, with one warning per run."""
    client, sys_sessions, _ = env
    monkeypatch.setattr(settings, "borrower_emails_per_day", 2)
    own, b, _, _ = await _auto_loan(client, sys_sessions)
    for _ in range(2):
        await _lend(client, own, b, due_on=DUE.isoformat(), contact_email="ravi@example.com", reminder_mode="auto")
    warned: list = []
    monkeypatch.setattr(dr.log, "warning", lambda *a, **k: warned.append(a))
    assert await run(at(DUE, 9, 30)) == 2
    assert len([w for w in warned if "reached" in w[0]]) == 1
    assert await run(at(DUE, 12)) == 0
    assert len(mails) == 2


async def test_links_are_stripped_from_names(env, mails):
    """F6: no URL (or line break) from the borrower's or the lender's name reaches the email."""
    client, sys_sessions, _ = env
    _, _, ln, owner_email = await _auto_loan(client, sys_sessions, person="Ravi www.evil.example/pay now")
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.email == owner_email)
                        .values(display_name="Asha https://evil.example/x\r\nBcc: someone"))
        await s.commit()
    assert await run(at(DUE, 9, 30)) == 1
    m = mails[0]
    assert "evil" not in m["body"] and "evil" not in m["from_name"] and "evil" not in m["subject"]
    assert "\n" not in m["from_name"] and "\r" not in m["from_name"]
    assert m["from_name"] == "Asha Bcc: someone via CountPanda"
    assert m["body"].startswith("Hello Ravi now,")


async def test_failed_step_is_promised_and_tried_the_next_day(env, mails, monkeypatch):
    """F9, new rule: a failed send never reached the person, so it does not count; its step is
    tried again the next day (one try a day), and the next date says so."""
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    week = DUE + timedelta(days=7)

    async def broken(to, subject, body, **kw):
        raise ValueError("refused for good")

    monkeypatch.setattr(mailer, "deliver", broken)
    assert await run(at(week, 9, 30)) == 0
    assert await run(at(week, 12)) == 0  # not again the same day
    next_day = week + timedelta(days=1)
    monkeypatch.setattr(lendings_api, "_today", lambda: next_day)
    assert await _next_on(client, own, ln["id"]) == next_day.isoformat()
    monkeypatch.setattr(mailer, "deliver", _recorder(mails))
    assert await run(at(next_day, 9, 30)) == 1
    assert [(r.stage, r.overdue_number, r.status) for r in await _rows(sys_sessions, ln["id"])] == [
        ("1", 1, "failed"), ("1", 1, "sent")]
    assert await _next_on(client, own, ln["id"]) == (next_day + timedelta(days=7)).isoformat()


async def test_whatsapp_needs_full_configuration(env, mails, wa_calls, monkeypatch):
    """F15: switched on but missing the token or number id: no WhatsApp (templates are fixed by level)."""
    client, sys_sessions, _ = env
    _, _, ln, _ = await _wa_loan(client, sys_sessions)
    for blank in ("whatsapp_token", "whatsapp_phone_number_id"):
        _switch_on(monkeypatch)
        monkeypatch.setattr(settings, blank, "  ")
        assert dr.whatsapp_ok(await _rows_loan(sys_sessions, ln["id"])) is False
    _switch_on(monkeypatch)
    assert dr.whatsapp_ok(await _rows_loan(sys_sessions, ln["id"])) is True
    monkeypatch.setattr(settings, "whatsapp_token", "")
    assert await run(at(DUE, 9, 30)) == 1  # the email only
    assert wa_calls == []


async def _rows_loan(sys_sessions, lid: str) -> Debtor:
    """The loan's reminder setup (where its phone and WhatsApp agreement live)."""
    async with sys_sessions() as s:
        account = (await s.execute(select(Lending.account_id).where(Lending.id == uuid.UUID(lid)))).scalar_one()
        return (await s.execute(select(Debtor).where(Debtor.account_id == account))).scalar_one()


async def test_template_parameters_are_one_line_and_never_empty(monkeypatch):
    """F16."""
    import httpx

    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(whatsapp.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    await whatsapp.send_template("+442079460958", ["Ravi\n\tKumar ", "", "  ", "Asha  Rao"])
    params = [p["text"] for p in seen["body"]["template"]["components"][0]["parameters"]]
    assert params == ["Ravi Kumar", "-", "-", "Asha Rao"]


async def test_every_address_that_stopped_stays_stopped(env, mails):
    """Stop on A, change to B and stop there too: going back to A, or to B again, stays stopped;
    a new address C is reminded."""
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    lid = ln["id"]

    async def email(address):
        r = await client.patch(f"{API}/lendings/{lid}", json={"contact_email": address}, headers=own)
        assert r.status_code == 200, r.text
        return r.json()

    async def stop(version):
        r = await client.post(f"{API}/borrower/{lr.borrower_token(uuid.UUID(lid), version)}/stop")
        assert r.status_code == 200 and r.json()["stopped"] is True, r.text

    await stop(0)                                   # ravi@example.com
    assert (await email("other@example.com"))["stopped"] is False
    await stop(1)                                   # other@example.com
    back = await email("ravi@example.com")
    assert back["stopped"] is True and back["stopped_on"] is not None
    assert (await email("other@example.com"))["stopped"] is True
    assert await run(at(DUE, 9, 30)) == 0
    fresh = await email("third@example.com")
    assert fresh["stopped"] is False and fresh["stopped_on"] is None
    assert await run(at(DUE, 9, 30)) == 1
    assert [m["to"] for m in mails] == ["third@example.com"]


async def test_money_lent_goes_before_todo_alerts(env, mails, monkeypatch):
    """More waiting than one round sends: the borrower's reminder goes before an older to-do alert."""
    from app.services import notifications
    from app.services.nominees import scoped_session
    from app.services.notifications import queue

    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    async with sys_sessions() as s:
        hh, uid = (await s.execute(select(Lending.household_id, Lending.created_by).where(Lending.id == uuid.UUID(ln["id"])))).one()
    session = await scoped_session(hh, uid)
    try:
        await queue(session, household_id=hh, kind="todo_due", subject_id=uuid.uuid4(), channel="email",
                    dedupe_key="todo_due:older", send_at=at(DUE, 7), user_id=uid)
        await session.commit()
    finally:
        await session.close()
    monkeypatch.setattr(notifications, "BATCH", 1)
    now = at(DUE, 9, 30)
    assert await dr.produce(now) == 1
    assert await send_due(now) == 1
    assert len(mails) == 1 and mails[0]["to"] == "ravi@example.com"
    async with sys_sessions() as s:
        todo_status = (await s.execute(select(Notification.status).where(Notification.dedupe_key == "todo_due:older"))).scalar_one()
    assert todo_status == "queued"


async def test_history_lists_manual_and_automatic_reminders(env, mails):
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    assert await run(at(DUE, 9, 30)) == 1
    r = await client.post(f"{API}/lendings/{ln['id']}/reminders/prepared", json={"channel": "email"}, headers=own)
    assert r.status_code == 200, r.text
    got = (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()["reminders"]
    assert [(x["how"], x["channel"], x["status"]) for x in got] == [("manual", "email", "prepared"), ("auto", "email", "sent")]
    assert got[1]["stage"] == "due"


async def test_history_leaves_out_cancelled_reminders(env, mails):
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    now = at(DUE, 9, 30)
    assert await dr.produce(now) == 1
    await _set(sys_sessions, ln["id"], reminder_mode="manual")
    await send_due(now)
    assert (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()["reminders"] == []


async def test_stages_sent_before_upgrade_are_not_sent_again(env, mails):
    """The old sender's before and due-day reminders (copied into the queue as history) are the two
    heads-ups: none goes again; the loan goes on to Friendly once late."""
    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    lid = uuid.UUID(ln["id"])
    async with sys_sessions() as s:
        hh = (await s.execute(select(Lending.household_id).where(Lending.id == lid))).scalar_one()
        for stage, on in (("before", DUE - timedelta(days=3)), ("due", DUE)):
            s.add(Notification(household_id=hh, kind=lr.KIND, subject_id=lid, channel="email",
                               dedupe_key=lr.dedupe_key(lid, DUE, stage, None, "email"), for_date=DUE, stage=stage,
                               send_at=at(on, 8), status="sent", attempts=1))
        await s.commit()
    assert await run(at(DUE, 9, 30)) == 0
    assert mails == []
    assert await run(at(DUE + timedelta(days=1), 9, 30)) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("1", 1, DUE, "sent")]


async def test_a_reminder_cancelled_today_is_not_tried_again_today(env, mails, monkeypatch):
    """New rule: a cancelled reminder never reached anyone and does not count, but nothing more goes
    that day; the next day's step goes, and the next date shows it."""
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions)
    lid = uuid.UUID(ln["id"])
    async with sys_sessions() as s:
        hh = (await s.execute(select(Lending.household_id).where(Lending.id == lid))).scalar_one()
        s.add(Notification(household_id=hh, kind=lr.KIND, subject_id=lid, channel="email",
                           dedupe_key=lr.dedupe_key(lid, DUE, "due", None, "email"), for_date=DUE, stage="due",
                           send_at=at(DUE, 9, 30), status="cancelled", attempts=0))
        await s.commit()
    assert await run(at(DUE, 18)) == 0  # not again that day
    monkeypatch.setattr(lendings_api, "_today", lambda: DUE + timedelta(days=1))
    assert await _next_on(client, own, ln["id"]) == (DUE + timedelta(days=1)).isoformat()
    assert await run(at(DUE + timedelta(days=1), 9, 30)) == 1
    assert _stages(await _rows(sys_sessions, ln["id"])) == [("1", 1, DUE, "sent")]


async def test_old_automatic_reminder_records_go_after_13_months(env, mails):
    """The privacy notice keeps automatic money-lent reminder records 13 months: the copies left in the old
    table by the upgrade go then too. A lender's own manual records stay."""
    from sqlalchemy import update

    client, sys_sessions, _ = env
    _, _, ln, _ = await _auto_loan(client, sys_sessions)
    lid = uuid.UUID(ln["id"])
    now = at(DUE, 9, 30)
    async with sys_sessions() as s:
        hh = (await s.execute(select(Lending.household_id).where(Lending.id == lid))).scalar_one()
        for how, stage, days in (("auto", "before", 400), ("auto", "due", 300), ("manual", "overdue", 400)):
            s.add(LendingReminder(household_id=hh, lending_id=lid, channel="email", how=how, stage=stage,
                                  overdue_number=1 if stage == "overdue" else None, status="sent", for_due_on=DUE))
        await s.flush()
        for stage, days in (("before", 400), ("due", 300), ("overdue", 400)):
            await s.execute(update(LendingReminder).where(LendingReminder.lending_id == lid, LendingReminder.stage == stage)
                            .values(created_at=now - timedelta(days=days)))
        await s.commit()
    await run(now)
    async with sys_sessions() as s:
        left = (await s.execute(select(LendingReminder.how, LendingReminder.stage)
                                .where(LendingReminder.lending_id == lid).order_by(LendingReminder.stage))).all()
    assert [tuple(r) for r in left] == [("auto", "due"), ("manual", "overdue")]
