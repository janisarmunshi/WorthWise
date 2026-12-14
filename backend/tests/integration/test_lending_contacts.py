"""Money lent: contacts, proof documents and reminders (schema and models)."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update

from app.core.config import settings
from app.db.rls import HOUSEHOLD_SCOPED_TABLES
from app.models.lending import Lending
from tests.integration.helpers import API, book, make_org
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
    assert ln.borrower_link_version == 0
    assert ln.stopped_at is None and ln.contact_phone is None
    assert ln.contact_email is None and ln.whatsapp_consent_at is None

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


async def test_changing_email_bumps_link_and_clears_stop(env):
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com")
    lid = uuid.UUID(ln["id"])

    async def state():
        async with sys_sessions() as s:
            row = (await s.execute(select(Lending).where(Lending.id == lid))).scalar_one()
            return row.borrower_link_version

    async def stop():
        async with sys_sessions() as s:
            await s.execute(update(Lending).where(Lending.id == lid).values(stopped_at=datetime(2026, 12, 1, 10, tzinfo=UTC), borrower_link_version=0))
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
    await stop()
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
