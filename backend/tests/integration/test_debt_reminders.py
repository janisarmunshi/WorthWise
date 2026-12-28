"""Reminders to people who owe you, sent through the queue (kind ``debt_reminder``).

The sender's zone is Asia/Kolkata (UTC+05:30); every run gets an explicit UTC ``now``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.api.v1 import debt_reminders as setup_api
from app.core.config import settings
from app.models.debtor import Debtor
from app.models.lending import Lending
from app.models.notification import Notification
from app.models.user import AppUser
from app.services import debt_reminders as dr
from app.services import lending_reminders as lr
from app.services import mailer, whatsapp
from app.services.notifications import run_notifications, send_due
from tests.integration.helpers import API, TEST_DB_URL, accounts_by_code, book, make_org
from tests.integration.test_lendings import _lend

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

IST = timedelta(hours=5, minutes=30)
RENT_DUE = date(2026, 11, 6)  # rent posted 1 Nov, 5 days to pay
LOAN_DUE = date(2026, 12, 20)


def at(d: date, hour: int, minute: int = 0) -> datetime:
    """A local (Asia/Kolkata) wall-clock time as the UTC instant the timer is given."""
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=UTC) - IST


@pytest.fixture
def mails(monkeypatch):
    sent: list[dict] = []

    async def deliver(to, subject, body, **kw):
        sent.append({"to": to, "subject": subject, "body": body, **kw})

    monkeypatch.setattr(mailer, "deliver", deliver)

    def no_background_send(*a, **k):
        raise AssertionError("reminders must go through mailer.deliver")

    monkeypatch.setattr(mailer, "send", no_background_send)
    return sent


@pytest.fixture
def wa_calls(monkeypatch):
    calls: list[tuple[str, list[str], str | None]] = []

    async def send_template(to, params, template=None):
        calls.append((to, params, template))

    monkeypatch.setattr(whatsapp, "send_template", send_template)
    return calls


def _setup(**over) -> dict:
    body = {
        "name": "Kofi", "email": "kofi@example.com", "phone": None, "enabled": True, "term_days": 5,
        "owed_since": None, "hold": False, "raised_level": None, "paused_until": None,
    }
    return body | over


async def _org(client, sys_sessions, tz: str | None = "Asia/Kolkata"):
    own, org = await make_org(client)
    b = await book(client, own, name="Flat 4B project")
    email = f"own-{org.hex[:8]}@example.com"
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.email == email).values(time_zone=tz))
        await s.commit()
    return own, b, email


async def _rent_account(client, own, b, name: str = "Rent: Kofi", *, primary: str | None = None) -> str:
    """A tenant's account under Receivables with 100 of rent posted on 1 Nov (``primary`` of it shown)."""
    codes = await accounts_by_code(client, own)
    r = await client.post(f"{API}/accounts", json={"name": name, "parent_account_id": codes["1300"]["id"]}, headers=own)
    assert r.status_code == 201, r.text
    acc = r.json()["id"]
    line = {"account_id": acc, "direction": "debit", "amount": "100", "memo": "secret memo about the flat"}
    other = {"account_id": b["income"], "direction": "credit", "amount": "100"}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
        other |= {"split_mode": "absolute", "split_primary": primary}
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": "2026-11-01", "currency": "USD", "status": "posted",
        "description": "November rent for the garden flat", "lines": [line, other],
    })
    assert r.status_code == 201, r.text
    return acc


async def _switch_on(client, own, acc: str, monkeypatch, **over) -> None:
    monkeypatch.setattr(setup_api, "_today", lambda: RENT_DUE)
    r = await client.put(f"{API}/accounts/{acc}/reminders", headers=own, json=_setup(**over))
    assert r.status_code == 200, r.text


async def _rent(client, sys_sessions, monkeypatch, *, primary: str | None = None, **over):
    own, b, email = await _org(client, sys_sessions)
    acc = await _rent_account(client, own, b, primary=primary)
    await _switch_on(client, own, acc, monkeypatch, **over)
    return own, b, acc, email


async def _debtor(sys_sessions, acc: str) -> Debtor:
    async with sys_sessions() as s:
        return (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(acc)))).scalar_one()


async def _rows(sys_sessions, debtor_id: uuid.UUID, kind: str = dr.KIND) -> list[Notification]:
    async with sys_sessions() as s:
        return list((await s.execute(
            select(Notification).where(Notification.kind == kind, Notification.subject_id == debtor_id)
            .order_by(Notification.send_at, Notification.id)
        )).scalars())


def _steps(rows) -> list[tuple]:
    return [(r.stage, r.stage_number, r.for_date, r.channel, r.status) for r in rows]


async def _pay(client, own, b, acc: str, amount: str = "100", day: str = "2026-11-07"):
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": day, "currency": "USD", "status": "posted",
        "lines": [{"account_id": b["cash"], "direction": "debit", "amount": amount},
                  {"account_id": acc, "direction": "credit", "amount": amount}],
    })
    assert r.status_code == 201, r.text


async def _auto_loan(client, sys_sessions, **extra):
    own, b, email = await _org(client, sys_sessions)
    ln = await _lend(client, own, b, due_on=LOAN_DUE.isoformat(), contact_email="ravi@example.com",
                     reminder_mode="auto", **extra)
    async with sys_sessions() as s:
        account = (await s.execute(select(Lending.account_id).where(Lending.id == uuid.UUID(ln["id"])))).scalar_one()
    return own, b, ln, str(account), email


# --- the brief's tests -------------------------------------------------------------------------


async def test_rent_reminder_goes_at_nine_with_footer_and_stop_link(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    _, _, acc, owner_email = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    day = RENT_DUE + timedelta(days=1)  # one day late: Friendly
    assert await run_notifications(at(day, 8, 59)) == 0
    assert mails == []
    assert await run_notifications(at(day, 9, 0)) == 1
    m = mails[0]
    assert m["to"] == "kofi@example.com" and m["reply_to"] == owner_email
    sender = m["from_name"].removesuffix(" via CountPanda")
    assert m["from_name"].endswith(" via CountPanda") and sender
    assert m["subject"] == f"A reminder from {sender}"
    assert m["body"].startswith("Hello Kofi,")
    assert "100.00 USD" in m["body"] and "outstanding since 6 Nov 2026" in m["body"]
    link = lr.debtor_link(d.id, d.link_version)
    assert m["body"].endswith(
        f"\n\n--\nStop these reminders: {link}\nAutomated message from countpanda.com, sent for {sender}")
    rows = await _rows(sys_sessions, d.id)
    assert _steps(rows) == [("1", 1, RENT_DUE, "email", "sent")]
    assert rows[0].dedupe_key == f"debt:{d.id}:{RENT_DUE.isoformat()}:1:1:email"
    assert rows[0].dedupe_key == dr.dedupe_key(d.id, RENT_DUE, 1, 1, "email")
    # once a day, and the repeat waits a week
    assert await run_notifications(at(day, 18)) == 0
    assert await run_notifications(at(day + timedelta(days=6), 9, 30)) == 0
    assert await run_notifications(at(day + timedelta(days=7), 9, 30)) == 1
    assert [(r.stage, r.stage_number) for r in await _rows(sys_sessions, d.id)] == [("1", 1), ("1", 2)]
    # the link in the email stops reminders
    token = link.split("token=")[1]
    r = await client.post(f"{API}/borrower/{token}/stop")
    assert r.status_code == 200 and r.json()["stopped"] is True


async def test_nothing_when_switched_off(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch, enabled=False)
    d = await _debtor(sys_sessions, acc)
    assert d.enabled is False
    for days in (-3, 0, 1, 15, 30):
        assert await run_notifications(at(RENT_DUE + timedelta(days=days), 9, 30)) == 0
    assert mails == [] and await _rows(sys_sessions, d.id) == []


async def test_nothing_after_stop(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    r = await client.post(f"{API}/borrower/{lr.debtor_token(d.id, d.link_version)}/stop")
    assert r.status_code == 200, r.text
    for days in (1, 15, 30):
        assert await run_notifications(at(RENT_DUE + timedelta(days=days), 9, 30)) == 0
    assert mails == [] and await _rows(sys_sessions, d.id) == []


async def test_paid_between_queue_and_send_sends_nothing(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    own, b, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    now = at(RENT_DUE + timedelta(days=1), 9, 30)
    assert await dr.produce(now) == 1
    await _pay(client, own, b, acc)
    assert await send_due(now) == 0
    assert mails == []
    assert [r.status for r in await _rows(sys_sessions, d.id)] == ["cancelled"]


async def test_ended_loan_stays_quiet(env, mails):
    """Review Focus 2: a loan the upgrade moved over ended for its due date gets nothing more."""
    client, sys_sessions, _ = env
    _, _, ln, acc, _ = await _auto_loan(client, sys_sessions)
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(acc))
                        .values(ended_for=LOAN_DUE, ended_noted=True))
        await s.commit()
    d = await _debtor(sys_sessions, acc)
    for days in (1, 2, 15, 30, 31, 45, 60):
        assert await run_notifications(at(LOAN_DUE + timedelta(days=days), 9, 30)) == 0
    assert mails == [] and await _rows(sys_sessions, d.id) == []
    assert (await _debtor(sys_sessions, acc)).ended_noted is True


async def test_loan_history_counts_old_sends(env, mails):
    """An old loan reminder sent today (level 1 by the pre-flight ruling) means no new one today,
    and Friendly's week counts from it."""
    client, sys_sessions, _ = env
    _, _, ln, acc, _ = await _auto_loan(client, sys_sessions)
    lid = uuid.UUID(ln["id"])
    d = await _debtor(sys_sessions, acc)
    day = LOAN_DUE + timedelta(days=7)
    async with sys_sessions() as s:
        s.add(Notification(household_id=d.household_id, kind=lr.KIND, subject_id=lid, channel="email",
                           dedupe_key=lr.dedupe_key(lid, LOAN_DUE, "overdue", 1, "email"), for_date=LOAN_DUE,
                           stage="overdue", stage_number=1, send_at=at(day, 8), status="sent", attempts=1))
        await s.commit()
    assert await run_notifications(at(day, 9, 30)) == 0
    assert await run_notifications(at(day + timedelta(days=6), 9, 30)) == 0
    assert mails == [] and await _rows(sys_sessions, d.id) == []
    assert await run_notifications(at(day + timedelta(days=7), 9, 30)) == 1
    assert _steps(await _rows(sys_sessions, d.id)) == [("1", 2, LOAN_DUE, "email", "sent")]
    # a loan's email carries the loan's own stop link (links sent before the upgrade keep working)
    assert f"Stop these reminders: {lr.borrower_link(lid, d.link_version)}\n" in mails[0]["body"]
    assert mails[0]["body"].startswith("Hello Ravi,")


async def test_hidden_split_counts_in_full_and_is_not_itemised(env, mails, monkeypatch):
    """Review Focus 5: 70 shown, 30 hidden; the email names 100 and nothing about the entries."""
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch, primary="70")
    assert await run_notifications(at(RENT_DUE + timedelta(days=1), 9, 30)) == 1
    text = mails[0]["subject"] + "\n" + mails[0]["body"]
    assert "100.00 USD" in text
    assert "70.00" not in text and "30.00" not in text
    for secret in ("secret memo", "garden flat", "Flat 4B", "Rent:", "Receivable"):
        assert secret not in text


async def test_final_limit_sets_ended_once(env, mails, monkeypatch):
    """Final's four sends for this due date are done: nothing goes, ended_for is set once (noted later)."""
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    first_final = RENT_DUE + timedelta(days=30)
    async with sys_sessions() as s:
        for n in range(1, 5):
            on = first_final + timedelta(days=3 * (n - 1))
            s.add(Notification(household_id=d.household_id, kind=dr.KIND, subject_id=d.id, channel="email",
                               dedupe_key=dr.dedupe_key(d.id, RENT_DUE, 3, n, "email"), for_date=RENT_DUE,
                               stage="3", stage_number=n, send_at=at(on, 9, 30), status="sent", attempts=1))
        await s.commit()
    later = first_final + timedelta(days=12)
    assert await run_notifications(at(later, 9, 30)) == 0
    got = await _debtor(sys_sessions, acc)
    assert got.ended_for == RENT_DUE and got.ended_noted is False
    # the morning email noted it; later runs do not raise it again
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.id == d.id).values(ended_noted=True))
        await s.commit()
    for days in (1, 3, 10):
        assert await run_notifications(at(later + timedelta(days=days), 9, 30)) == 0
    got = await _debtor(sys_sessions, acc)
    assert got.ended_for == RENT_DUE and got.ended_noted is True
    assert mails == [] and len(await _rows(sys_sessions, d.id)) == 4


async def test_daily_cap_counts_both_kinds(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    monkeypatch.setattr(settings, "borrower_emails_per_day", 2)
    own, b, _ = await _org(client, sys_sessions)
    accs = []
    for name in ("Rent: Kofi", "Rent: Ama"):
        acc = await _rent_account(client, own, b, name)
        await _switch_on(client, own, acc, monkeypatch, email=f"{name[6:].lower()}@example.com")
        accs.append(acc)
    d = await _debtor(sys_sessions, accs[0])
    now = at(RENT_DUE + timedelta(days=1), 9, 30)
    async with sys_sessions() as s:  # an old-kind email queued earlier today counts too
        s.add(Notification(household_id=d.household_id, kind=lr.KIND, subject_id=uuid.uuid4(), channel="email",
                           dedupe_key=f"lending:{uuid.uuid4()}:x", for_date=RENT_DUE, stage="due",
                           send_at=now - timedelta(minutes=5), status="sent", attempts=1))
        await s.commit()
    warned: list = []
    monkeypatch.setattr(dr.log, "warning", lambda *a, **k: warned.append(a))
    assert await run_notifications(now) == 1
    assert len(mails) == 1
    assert len([w for w in warned if "reached" in w[0]]) == 1
    assert await run_notifications(now + timedelta(hours=2)) == 0
    assert len(mails) == 1


async def test_debt_reminders_go_before_todo_alerts(env, mails, monkeypatch):
    """More waiting than one round sends: the reminder goes before an older to-do alert."""
    from app.services import notifications
    from app.services.nominees import scoped_session
    from app.services.notifications import queue

    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    day = RENT_DUE + timedelta(days=1)
    session = await scoped_session(d.household_id, d.set_up_by)
    try:
        await queue(session, household_id=d.household_id, kind="todo_due", subject_id=uuid.uuid4(), channel="email",
                    dedupe_key="todo_due:older", send_at=at(day, 7), user_id=d.set_up_by)
        await session.commit()
    finally:
        await session.close()
    monkeypatch.setattr(notifications, "BATCH", 1)
    now = at(day, 9, 30)
    assert await dr.produce(now) == 1
    assert await send_due(now) == 1
    assert len(mails) == 1 and mails[0]["to"] == "kofi@example.com"
    async with sys_sessions() as s:
        status = (await s.execute(select(Notification.status).where(Notification.dedupe_key == "todo_due:older"))).scalar_one()
    assert status == "queued"
    from app.services import notification_kinds  # noqa: F401
    assert dr.KIND in notifications.KINDS and lr.KIND not in notifications.KINDS
    assert notifications.KINDS[dr.KIND].rank == 1


# --- more of the sender's rules ---------------------------------------------------------------


async def test_paused_then_resumed(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    resume = RENT_DUE + timedelta(days=4)
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch, paused_until=resume.isoformat())
    d = await _debtor(sys_sessions, acc)
    assert await run_notifications(at(RENT_DUE + timedelta(days=1), 9, 30)) == 0
    assert await run_notifications(at(resume - timedelta(days=1), 9, 30)) == 0
    assert await run_notifications(at(resume, 9, 30)) == 1
    assert _steps(await _rows(sys_sessions, d.id)) == [("1", 1, RENT_DUE, "email", "sent")]


async def test_paused_between_queue_and_send_then_goes_another_day(env, mails, monkeypatch):
    """A step cancelled at send time (here: paused) is not lost: it goes once the pause is over."""
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    day = RENT_DUE + timedelta(days=1)
    assert await dr.produce(at(day, 9, 30)) == 1
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.id == d.id).values(paused_until=day + timedelta(days=2)))
        await s.commit()
    assert await send_due(at(day, 9, 30)) == 0
    assert await run_notifications(at(day, 12)) == 0  # nothing more that day
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.id == d.id).values(paused_until=None))
        await s.commit()
    assert await run_notifications(at(day, 15)) == 0  # one try a day, even when cancelled
    assert await run_notifications(at(day + timedelta(days=1), 9, 30)) == 1
    rows = await _rows(sys_sessions, d.id)
    assert [(r.stage, r.stage_number, r.status) for r in rows] == [("1", 1, "cancelled"), ("1", 1, "sent")]
    assert rows[1].dedupe_key == dr.dedupe_key(d.id, RENT_DUE, 1, 1, "email")
    assert rows[0].dedupe_key.startswith(dr.dedupe_key(d.id, RENT_DUE, 1, 1, "email") + ":")


async def test_left_over_from_an_earlier_step_is_dropped(env, mails, monkeypatch):
    """A row still waiting after its step has passed (here: Friendly went, the next day the old row
    would be a second send) is cancelled at send time."""
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    day = RENT_DUE + timedelta(days=1)
    async with sys_sessions() as s:
        s.add(Notification(household_id=d.household_id, kind=dr.KIND, subject_id=d.id, channel="email",
                           dedupe_key=dr.dedupe_key(d.id, RENT_DUE, 0, 1, "email"), for_date=RENT_DUE,
                           stage="0", stage_number=1, send_at=at(day - timedelta(days=4), 9, 30), status="queued",
                           attempts=0, user_id=d.set_up_by))
        await s.commit()
    assert await send_due(at(day, 9, 30)) == 0
    assert [(r.stage, r.status) for r in await _rows(sys_sessions, d.id)] == [("0", "cancelled")]


async def test_mixed_currency_account_is_skipped(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    own, b, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    from tests.integration.helpers import add_rate

    await add_rate(client, own, "EUR", "USD", "1.1", "2026-10-01")
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": "2026-11-02", "currency": "EUR", "status": "posted",
        "lines": [{"account_id": acc, "direction": "debit", "amount": "50"},
                  {"account_id": b["income"], "direction": "credit", "amount": "50"}],
    })
    assert r.status_code == 201, r.text
    assert await run_notifications(at(RENT_DUE + timedelta(days=1), 9, 30)) == 0
    assert mails == [] and await _rows(sys_sessions, d.id) == []


async def test_loan_email_names_due_date_and_interest(env, mails):
    client, sys_sessions, _ = env
    own, _, ln, acc, _ = await _auto_loan(client, sys_sessions, interest_rate="6.50")
    r = await client.put(f"{API}/debt-reminders/settings", headers=own, json={"heads_up": True, "levels": [
        {"start_days": 3, "every_days": None, "max_count": 2,
         "subject": "Due {due date}", "body": "Hi {name}, {amount owed} at {interest rate}.\nNo rate line {interest rate}"},
        {"start_days": 1, "every_days": 7, "max_count": None, "subject": None, "body": None},
        {"start_days": 15, "every_days": 5, "max_count": None, "subject": None, "body": None},
        {"start_days": 30, "every_days": 3, "max_count": 4, "subject": None, "body": None},
    ]})
    assert r.status_code == 200, r.text
    assert await run_notifications(at(LOAN_DUE - timedelta(days=3), 9, 30)) == 1
    m = mails[0]
    assert m["subject"] == "Due 20 Dec 2026"
    assert m["body"].startswith("Hi Ravi, 1,000.00 USD at 6.5%.")


async def test_sender_who_left_is_replaced_by_the_first_owner(env, mails, monkeypatch):
    from app.models.household import HouseholdMember
    from tests.integration.helpers import auth, dev

    client, sys_sessions, _ = env
    own, org = await make_org(client)
    b = await book(client, own)
    owner_email = f"own-{org.hex[:8]}@example.com"
    acc = await _rent_account(client, own, b)
    await _switch_on(client, own, acc, monkeypatch)
    handle = f"second-{org.hex[:6]}"
    second = auth(dev(handle, org, "owner"))
    assert (await client.get(f"{API}/me", headers=second)).status_code == 200
    async with sys_sessions() as s:  # the second owner switched it on, then left
        second_id = (await s.execute(select(AppUser.id).where(AppUser.email == f"{handle}@example.com"))).scalar_one()
        await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(acc)).values(set_up_by=second_id))
        debtor = (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(acc)))).scalar_one()
        assert (await lr.sender_for(s, debtor, None)).user_id == second_id  # while still a member
        await s.execute(update(HouseholdMember).where(HouseholdMember.user_id == second_id).values(status="suspended"))
        first = (await s.execute(select(AppUser).where(AppUser.email == owner_email))).scalar_one()
        await s.commit()
    name = (first.display_name or "").strip() or first.email
    day = RENT_DUE + timedelta(days=1)
    assert await run_notifications(datetime(day.year, day.month, day.day, 10, tzinfo=UTC)) == 1  # first owner: UTC
    m = mails[0]
    assert m["reply_to"] == first.email and m["from_name"] == f"{name} via CountPanda"
    assert m["body"].endswith(f"Automated message from countpanda.com, sent for {name}")


async def test_links_are_stripped_from_names(env, mails, monkeypatch):
    client, sys_sessions, _ = env
    _, _, acc, owner_email = await _rent(client, sys_sessions, monkeypatch, name="Kofi www.evil.example/pay now")
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.email == owner_email)
                        .values(display_name="Asha https://evil.example/x\r\nBcc: someone"))
        await s.commit()
    assert await run_notifications(at(RENT_DUE + timedelta(days=1), 9, 30)) == 1
    m = mails[0]
    assert "evil" not in m["body"] and "evil" not in m["from_name"] and "evil" not in m["subject"]
    assert m["from_name"] == "Asha Bcc: someone via CountPanda"
    assert m["body"].startswith("Hello Kofi now,")


# --- WhatsApp (off in production; tested with the fake) ---------------------------------------

PHONE = "+442079460958"


def _wa_on(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "whatsapp_token", "tok")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "12345")


async def _agree(sys_sessions, acc: str, phone: str | None = PHONE, consent: bool = True):
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(acc)).values(
            phone=phone, whatsapp_consent_at=datetime.now(UTC) if consent else None))
        await s.commit()


async def test_whatsapp_when_ready_and_agreed(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _wa_on(monkeypatch)
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    await _agree(sys_sessions, acc)
    d = await _debtor(sys_sessions, acc)
    day = RENT_DUE + timedelta(days=1)
    assert await run_notifications(at(day, 9, 30)) == 2
    assert len(mails) == 1 and len(wa_calls) == 1
    to, params, template = wa_calls[0]
    assert to == PHONE and template == "debt_level_1"
    assert params == ["Kofi", "100.00 USD", "6 Nov 2026", mails[0]["from_name"].removesuffix(" via CountPanda")]
    assert sorted((r.channel, r.stage, r.status) for r in await _rows(sys_sessions, d.id)) == [
        ("email", "1", "sent"), ("whatsapp", "1", "sent")]
    assert await run_notifications(at(day, 18)) == 0
    # two channels of one step count as one send: the next Friendly is a week on, numbered 2
    assert await run_notifications(at(day + timedelta(days=7), 9, 30)) == 2
    assert sorted((r.channel, r.stage_number) for r in await _rows(sys_sessions, d.id)) == [
        ("email", 1), ("email", 2), ("whatsapp", 1), ("whatsapp", 2)]


async def test_no_whatsapp_unless_ready_agreed_and_numbered(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    await _agree(sys_sessions, acc)
    day = RENT_DUE + timedelta(days=1)
    assert await run_notifications(at(day, 9, 30)) == 1  # switched off: the email only
    assert wa_calls == []
    _wa_on(monkeypatch)
    for blank in ("whatsapp_token", "whatsapp_phone_number_id"):
        monkeypatch.setattr(settings, blank, " ")
        assert dr.whatsapp_ready() is False
        _wa_on(monkeypatch)
    assert dr.whatsapp_ready() is True
    await _agree(sys_sessions, acc, consent=False)
    assert dr.whatsapp_ok(await _debtor(sys_sessions, acc)) is False
    await _agree(sys_sessions, acc, phone=None)
    assert dr.whatsapp_ok(await _debtor(sys_sessions, acc)) is False


async def test_whatsapp_withdrawn_after_queuing_sends_nothing(env, mails, wa_calls, monkeypatch):
    client, sys_sessions, _ = env
    _wa_on(monkeypatch)
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    await _agree(sys_sessions, acc)
    d = await _debtor(sys_sessions, acc)
    now = at(RENT_DUE + timedelta(days=1), 9, 30)
    assert await dr.produce(now) == 2
    await _agree(sys_sessions, acc, consent=False)
    assert await send_due(now) == 1
    assert wa_calls == [] and len(mails) == 1
    assert sorted((r.channel, r.status) for r in await _rows(sys_sessions, d.id)) == [
        ("email", "sent"), ("whatsapp", "cancelled")]


async def test_archived_account_is_not_reminded(env, mails, monkeypatch):
    """An archived receivable is never reminded: nothing is queued for it, and a row queued while it
    was active is cancelled at send time."""
    from app.models.account import Account

    client, sys_sessions, _ = env
    own, b, _ = await _org(client, sys_sessions)
    archived = await _rent_account(client, own, b, "Rent: Kofi")
    later = await _rent_account(client, own, b, "Rent: Ama")
    for acc, who in ((archived, "kofi"), (later, "ama")):
        await _switch_on(client, own, acc, monkeypatch, email=f"{who}@example.com")

    async def archive(acc: str) -> None:
        async with sys_sessions() as s:
            await s.execute(update(Account).where(Account.id == uuid.UUID(acc)).values(is_active=False))
            await s.commit()

    now = at(RENT_DUE + timedelta(days=1), 9, 30)
    await archive(archived)
    assert await dr.produce(now) == 1  # only the active one
    d_archived, d_later = await _debtor(sys_sessions, archived), await _debtor(sys_sessions, later)
    assert await _rows(sys_sessions, d_archived.id) == []
    await archive(later)  # archived after its reminder was queued
    assert await send_due(now) == 0
    assert mails == []
    assert [r.status for r in await _rows(sys_sessions, d_later.id)] == ["cancelled"]


async def test_debt_reminder_rows_purged_after_13_months(env, mails, monkeypatch):
    """Retention guard: debt_reminder rows go through the queue's purge_old like every other kind."""
    from app.services.notifications import purge_old

    client, sys_sessions, _ = env
    _, _, acc, _ = await _rent(client, sys_sessions, monkeypatch)
    d = await _debtor(sys_sessions, acc)
    now = datetime(2028, 1, 10, 9, tzinfo=UTC)
    async with sys_sessions() as s:
        for n, (status, days) in enumerate((("sent", 398), ("failed", 398), ("sent", 300)), start=1):
            s.add(Notification(household_id=d.household_id, kind=dr.KIND, subject_id=d.id, channel="email",
                               dedupe_key=dr.dedupe_key(d.id, RENT_DUE, 1, n, "email"), for_date=RENT_DUE,
                               stage="1", stage_number=n, send_at=now - timedelta(days=days), status=status,
                               attempts=1, created_at=now - timedelta(days=days)))
        await s.commit()
    await purge_old(now)
    assert sorted((r.stage_number, r.status) for r in await _rows(sys_sessions, d.id)) == [(3, "sent")]
