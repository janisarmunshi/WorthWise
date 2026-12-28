"""Money lent: contacts, proof documents and reminders (schema and models)."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, update

from app.core.config import settings
from app.db.rls import HOUSEHOLD_SCOPED_TABLES
from app.models.debtor import Debtor
from app.models.lending import Lending
from tests.integration.helpers import API, auth, book, dev, make_org
from tests.integration.test_lendings import _lend
from tests.integration.test_nominees import _open_nominee, _project_world, mails  # noqa: F401


async def test_new_columns_default_for_existing_loans(env):
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    body = {
        "person": "Ravi", "project_id": b["project"], "currency": "USD",
        "lent_on": "2026-06-01", "amount": "1000", "pay_account_id": b["cash"],
    }
    r = await client.post(f"{API}/lendings", json=body, headers=own)
    assert r.status_code == 201, r.text

    async with sys_sessions() as s:
        ln = (await s.execute(select(Lending).where(Lending.id == uuid.UUID(r.json()["id"])))).scalar_one()
    assert ln.reminder_mode == "manual"
    # no contacts given: no reminder setup (contacts, stops and the link version live there)
    async with sys_sessions() as s:
        assert (await s.execute(select(Debtor).where(Debtor.account_id == ln.account_id))).first() is None
    assert r.json()["contact_phone"] is None and r.json()["contact_email"] is None
    assert r.json()["stopped"] is False and r.json()["whatsapp_agreed"] is False

    assert "lending_reminder" in HOUSEHOLD_SCOPED_TABLES
    assert "lending_document" in HOUSEHOLD_SCOPED_TABLES
    assert settings.whatsapp_enabled is False
    assert settings.whatsapp_token == "" and settings.whatsapp_phone_number_id == ""
    assert settings.whatsapp_template == ""


# --- Task 2: contacts and reminder method ---------------------------------------------------------



AUTO_TEXT = "automatic reminders need a due date and the borrower's email"


def _body(b, **extra):
    return {"person": "Ravi", "project_id": b["project"], "currency": "USD", "lent_on": "2026-06-01",
            "amount": "1000", "pay_account_id": b["cash"]} | extra


async def test_contacts_are_normalised_and_returned(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.post(f"{API}/lendings", json=_body(b, contact_phone="+44 (20) 7946-0958", contact_email="Ravi@Example.com "), headers=own)
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["contact_phone"] == "+442079460958"
    assert got["contact_email"] == "ravi@example.com"
    assert got["reminder_mode"] == "manual"
    assert got["stopped"] is False and got["stopped_on"] is None
    assert got["whatsapp_agreed"] is False and got["whatsapp_available"] is False


async def test_phone_without_country_code_is_refused(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.post(f"{API}/lendings", json=_body(b, contact_phone="98765 43210"), headers=own)
    assert r.status_code == 422
    assert "country code" in r.text
    r = await client.post(f"{API}/lendings", json=_body(b, contact_phone="+12345"), headers=own)
    assert r.status_code == 422
    r = await client.post(f"{API}/lendings", json=_body(b, contact_phone="+\u0664\u0664\u0662\u0660\u0667\u0669\u0664\u0666\u0660\u0669\u0665\u0668"), headers=own)
    assert r.status_code == 422


async def test_invalid_email_is_refused(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.post(f"{API}/lendings", json=_body(b, contact_email="ravi@example"), headers=own)
    assert r.status_code == 422
    assert "valid email" in r.text


async def test_auto_needs_due_date_and_email(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.post(f"{API}/lendings", json=_body(b, reminder_mode="auto", due_on="2026-12-30"), headers=own)
    assert r.status_code == 422 and r.json()["detail"] == AUTO_TEXT
    ln = await _lend(client, own, b, contact_email="ravi@example.com")
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"reminder_mode": "auto"}, headers=own)
    assert r.status_code == 422 and r.json()["detail"] == AUTO_TEXT
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"reminder_mode": "auto", "due_on": "2026-12-30"}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["reminder_mode"] == "auto"


async def test_changing_email_bumps_link_and_leaves_the_stop_with_its_address(env):
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com")
    lid = uuid.UUID(ln["id"])
    account = uuid.UUID(ln["account_id"])

    async def state():
        async with sys_sessions() as s:
            row = (await s.execute(select(Debtor).where(Debtor.account_id == account))).scalar_one()
            return row.link_version

    async def stop(address="ravi@example.com"):
        async with sys_sessions() as s:
            when = datetime(2026, 12, 1, 10, tzinfo=UTC).isoformat()
            await s.execute(update(Debtor).where(Debtor.account_id == account).values(stops={address: when}, link_version=0))
            await s.commit()

    async def patch(**body):
        r = await client.patch(f"{API}/lendings/{lid}", json=body, headers=own)
        assert r.status_code == 200, r.text
        return r.json()

    await stop()
    got = await patch(contact_email="RAVI@example.com")
    assert got["stopped"] is True and got["stopped_on"] == "2026-12-01" and await state() == 0
    got = await patch(reminder_mode="off")
    assert got["stopped"] is True and await state() == 0
    got = await patch(contact_email="new@example.com")
    assert got["stopped"] is False and got["stopped_on"] is None and await state() == 1
    await stop("new@example.com")
    got = await patch(contact_email=None)
    assert got["stopped"] is False and got["contact_email"] is None and await state() == 1


async def test_reading_contacts_needs_only_view(env, mails):  # noqa: F811
    client, _, _ = env
    w = await _project_world(client)
    india = w["India"]["project"]
    lid = w["India"]["lending"]
    r = await client.patch(f"{API}/lendings/{lid}", json={"contact_phone": "+442079460958"}, headers=w["own"])
    assert r.status_code == 200, r.text
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[india])
    r = await client.get(f"{API}/lendings/{lid}", headers=view)
    assert r.status_code == 200, r.text
    assert r.json()["contact_phone"] == "+442079460958"
    r = await client.patch(f"{API}/lendings/{lid}", json={"contact_phone": "+442079460000"}, headers=view)
    assert r.status_code == 403


# --- Task 4: the prepared message -----------------------------------------------------------------


async def _rows(sys_sessions, lid):
    from app.models.lending import LendingReminder

    async with sys_sessions() as s:
        return list((await s.execute(select(LendingReminder).where(LendingReminder.lending_id == uuid.UUID(lid)))).scalars())


def _today_utc(monkeypatch):
    from app.api.v1 import lendings as lendings_api

    today = datetime.now(UTC).date()
    monkeypatch.setattr(lendings_api, "_today", lambda: today)
    return today


async def test_prepared_records_one_row_per_channel_per_day(env, monkeypatch):
    client, sys_sessions, _ = env
    today = _today_utc(monkeypatch)
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_phone="+442079460958", contact_email="ravi@example.com", due_on=str(today.replace(year=today.year + 1)))
    url = f"{API}/lendings/{ln['id']}/reminders/prepared"
    for _ in range(2):
        r = await client.post(url, json={"channel": "email"}, headers=own)
        assert r.status_code == 200, r.text
        assert "Hello Ravi" in r.json()["text"] and "1,000.00 USD" in r.json()["text"]
        assert r.json()["subject"].startswith("A reminder about the money from ")
    rows = await _rows(sys_sessions, ln["id"])
    assert [(x.channel, x.how, x.status, x.stage, x.overdue_number) for x in rows] == [("email", "manual", "prepared", "due", None)]
    assert rows[0].for_due_on == today.replace(year=today.year + 1)

    r = await client.post(url, json={"channel": "whatsapp"}, headers=own)
    assert r.status_code == 200, r.text
    # the owner sends it themselves, so it says it was sent with CountPanda, not that it is automated
    assert r.json()["text"].endswith("\n\n--\nReminder sent with CountPanda (countpanda.com)")
    rows = await _rows(sys_sessions, ln["id"])
    assert sorted(x.channel for x in rows) == ["email", "whatsapp"]

    got = (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()
    assert {x["channel"] for x in got["reminders"]} == {"email", "whatsapp"}
    assert all(x["how"] == "manual" and x["status"] == "prepared" for x in got["reminders"])

    # a later day records again: back-date the stored email row by a day
    from app.models.lending import LendingReminder

    async with sys_sessions() as s2:
        await s2.execute(update(LendingReminder).where(LendingReminder.lending_id == uuid.UUID(ln["id"]), LendingReminder.channel == "email")
                         .values(created_at=datetime.now(UTC) - timedelta(days=1)))
        await s2.commit()
    assert (await client.post(url, json={"channel": "email"}, headers=own)).status_code == 200
    assert len([x for x in await _rows(sys_sessions, ln["id"]) if x.channel == "email"]) == 2


async def test_prepared_overdue_and_no_due_date_rows(env, monkeypatch):
    client, sys_sessions, _ = env
    today = _today_utc(monkeypatch)
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    late = await _lend(client, own, b, due_on="2026-06-10", contact_email="ravi@example.com")
    r = await client.post(f"{API}/lendings/{late['id']}/reminders/prepared", json={"channel": "email"}, headers=own)
    assert "was due on 10 Jun 2026 and is still outstanding" in r.json()["text"]
    row = (await _rows(sys_sessions, late["id"]))[0]
    assert (row.stage, row.overdue_number, row.for_due_on) == ("overdue", None, date(2026, 6, 10))
    none = await _lend(client, own, b, contact_email="ravi@example.com")
    r = await client.post(f"{API}/lendings/{none['id']}/reminders/prepared", json={"channel": "email"}, headers=own)
    assert "is still outstanding" in r.json()["text"]
    row = (await _rows(sys_sessions, none["id"]))[0]
    assert (row.stage, row.for_due_on) == ("due", date(2026, 6, 1))
    assert today  # patched day in use


async def test_prepared_refused_when_settled_or_no_contact(env, monkeypatch):
    client, _, _ = env
    _today_utc(monkeypatch)
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b)
    url = f"{API}/lendings/{ln['id']}/reminders/prepared"
    r = await client.post(url, json={"channel": "whatsapp"}, headers=own)
    assert r.status_code == 422 and r.json()["detail"] == "add the borrower's mobile first"
    r = await client.post(url, json={"channel": "email"}, headers=own)
    assert r.status_code == 422 and r.json()["detail"] == "add the borrower's email first"
    await client.patch(f"{API}/lendings/{ln['id']}", json={"contact_email": "ravi@example.com"}, headers=own)
    r = await client.post(f"{API}/lendings/{ln['id']}/entries", json={"kind": "write_off", "on": "2026-06-02", "principal": "1000"}, headers=own)
    assert r.status_code == 201, r.text
    r = await client.post(url, json={"channel": "email"}, headers=own)
    assert r.status_code == 422 and r.json()["detail"] == "this loan is settled"
    r = await client.post(url, json={"channel": "sms"}, headers=own)
    assert r.status_code == 422


async def test_lender_falls_back_to_first_owner(env, monkeypatch):
    from app.models.user import AppUser

    client, sys_sessions, _ = env
    _today_utc(monkeypatch)
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    async with sys_sessions() as s:
        first = (await s.execute(select(AppUser).where(AppUser.email.like(f"{own['Authorization'].split(':')[1]}@%")))).scalar_one()
        who = first.display_name or first.email
    # a second owner (joins later) creates the loan, so the creator is not the first owner
    second = auth(dev(f"second-{org.hex[:6]}", org, "owner"))
    assert (await client.get(f"{API}/me", headers=second)).status_code == 200
    ln = await _lend(client, second, b, contact_email="ravi@example.com")
    lid = uuid.UUID(ln["id"])
    async with sys_sessions() as s:
        created_by = (await s.execute(select(Lending.created_by).where(Lending.id == lid))).scalar_one()
        assert created_by != first.id
        await s.execute(update(Lending).where(Lending.id == lid).values(created_by=None))
        await s.commit()
    r = await client.post(f"{API}/lendings/{lid}/reminders/prepared", json={"channel": "email"}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["subject"] == f"A reminder about the money from {who}"
    assert f"Thank you,\n{who}\n\n--\n" in r.json()["text"]


# --- final review fixes ------------------------------------------------------------------------


async def test_read_only_user_cannot_prepare_a_reminder(env, monkeypatch):
    """F12: a viewer (report.view only) gets 403 on the prepared message."""
    client, sys_sessions, _ = env
    _today_utc(monkeypatch)
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com")
    viewer = auth(dev(f"view-{org.hex[:6]}", org, "viewer"))
    assert (await client.get(f"{API}/me", headers=viewer)).status_code == 200
    r = await client.post(f"{API}/lendings/{ln['id']}/reminders/prepared", json={"channel": "email"}, headers=viewer)
    assert r.status_code == 403
    assert await _rows(sys_sessions, ln["id"]) == []


async def test_new_phone_needs_whatsapp_agreement_again(env):
    """F14: a different number clears the borrower's WhatsApp agreement; the same number keeps it."""
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_phone="+442079460958")
    lid = uuid.UUID(ln["id"])
    account = uuid.UUID(ln["account_id"])
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.account_id == account).values(whatsapp_consent_at=datetime.now(UTC)))
        await s.commit()
    r = await client.patch(f"{API}/lendings/{lid}", json={"contact_phone": "+44 20 7946 0958"}, headers=own)
    assert r.status_code == 200 and r.json()["whatsapp_agreed"] is True
    r = await client.patch(f"{API}/lendings/{lid}", json={"contact_phone": "+442079460000"}, headers=own)
    assert r.status_code == 200 and r.json()["whatsapp_agreed"] is False
    async with sys_sessions() as s:
        assert (await s.execute(select(Debtor.whatsapp_consent_at).where(Debtor.account_id == account))).scalar_one() is None


# --- reminders to people who owe you: the loan's contacts live on its account's setup -------------


async def _setup_row(sys_sessions, account_id):
    from app.models.debtor import Debtor

    async with sys_sessions() as s:
        return (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(str(account_id))))).scalar_one_or_none()


async def test_loan_api_contacts_live_on_the_setup(env):
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com", contact_phone="+442079460958")
    d = await _setup_row(sys_sessions, ln["account_id"])
    assert (d.name, d.email, d.phone, d.enabled, d.link_version) == ("Ravi", "ravi@example.com", "+442079460958", False, 0)
    assert d.whatsapp_consent_at is None and d.set_up_by is None
    setup = (await client.get(f"{API}/accounts/{ln['account_id']}/reminders", headers=own)).json()
    assert (setup["email"], setup["phone"]) == ("ravi@example.com", "+442079460958")

    # the same contact rule as the setup screen: a new email only raises the link, a new phone only clears WhatsApp
    async with sys_sessions() as s:
        from app.models.debtor import Debtor

        await s.execute(update(Debtor).where(Debtor.id == d.id).values(whatsapp_consent_at=datetime.now(UTC)))
        await s.commit()
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"contact_email": "new@example.com"}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["contact_email"] == "new@example.com" and r.json()["whatsapp_agreed"] is True
    d = await _setup_row(sys_sessions, ln["account_id"])
    assert (d.email, d.link_version) == ("new@example.com", 1) and d.whatsapp_consent_at is not None
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"contact_phone": "+442079460000"}, headers=own)
    assert r.status_code == 200 and r.json()["whatsapp_agreed"] is False
    d = await _setup_row(sys_sessions, ln["account_id"])
    assert (d.phone, d.link_version, d.whatsapp_consent_at) == ("+442079460000", 1, None)

    # changed on the setup screen, the loan shows it
    r = await client.put(f"{API}/accounts/{ln['account_id']}/reminders", headers=own, json={
        "name": "Ravi", "email": "third@example.com", "phone": None, "enabled": False, "term_days": 0,
        "owed_since": None, "hold": False, "raised_level": None, "paused_until": None})
    assert r.status_code == 200, r.text
    got = (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()
    assert got["contact_email"] == "third@example.com" and got["contact_phone"] is None

    # a loan made without contacts has no setup until one is given
    bare = await _lend(client, own, b)
    assert await _setup_row(sys_sessions, bare["account_id"]) is None
    r = await client.patch(f"{API}/lendings/{bare['id']}", json={"notes": "x"}, headers=own)
    assert r.status_code == 200 and await _setup_row(sys_sessions, bare["account_id"]) is None
    r = await client.patch(f"{API}/lendings/{bare['id']}", json={"contact_phone": "+442079460958"}, headers=own)
    assert r.status_code == 200, r.text
    d = await _setup_row(sys_sessions, bare["account_id"])
    assert (d.name, d.phone, d.email, d.enabled) == ("Ravi", "+442079460958", None, False)


async def test_auto_mode_is_the_setup_switch(env):
    from app.models.user import AppUser

    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com", due_on="2027-06-01", reminder_mode="auto")
    assert ln["reminder_mode"] == "auto"
    d = await _setup_row(sys_sessions, ln["account_id"])
    async with sys_sessions() as s:
        row = (await s.execute(select(Lending).where(Lending.id == uuid.UUID(ln["id"])))).scalar_one()
        me = (await s.execute(select(AppUser.id).where(AppUser.id == row.created_by))).scalar_one()
    assert row.reminder_mode == "manual" and d.enabled is True and d.set_up_by == me

    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"reminder_mode": "off"}, headers=own)
    assert r.status_code == 200 and r.json()["reminder_mode"] == "off" and r.json()["next_reminder_on"] is None
    d = await _setup_row(sys_sessions, ln["account_id"])
    async with sys_sessions() as s:
        assert (await s.execute(select(Lending.reminder_mode).where(Lending.id == uuid.UUID(ln["id"])))).scalar_one() == "off"
    assert d.enabled is False

    # switched on from the setup screen: the loan reads automatic
    r = await client.put(f"{API}/accounts/{ln['account_id']}/reminders", headers=own, json={
        "name": "Ravi", "email": "ravi@example.com", "phone": None, "enabled": True, "term_days": 0,
        "owed_since": None, "hold": False, "raised_level": None, "paused_until": None})
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()["reminder_mode"] == "auto"
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"reminder_mode": "manual"}, headers=own)
    assert r.status_code == 200 and r.json()["reminder_mode"] == "manual"
    assert (await _setup_row(sys_sessions, ln["account_id"])).enabled is False


async def test_manual_prepare_uses_setup_contacts(env, monkeypatch):
    client, _, _ = env
    _today_utc(monkeypatch)
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b)
    url = f"{API}/lendings/{ln['id']}/reminders/prepared"
    assert (await client.post(url, json={"channel": "email"}, headers=own)).status_code == 422
    r = await client.put(f"{API}/accounts/{ln['account_id']}/reminders", headers=own, json={
        "name": "Ravi", "email": "ravi@example.com", "phone": "+442079460958", "enabled": False, "term_days": 0,
        "owed_since": None, "hold": False, "raised_level": None, "paused_until": None})
    assert r.status_code == 200, r.text
    for channel in ("email", "whatsapp"):
        r = await client.post(url, json={"channel": channel}, headers=own)
        assert r.status_code == 200, r.text
        assert "Hello Ravi" in r.json()["text"]
