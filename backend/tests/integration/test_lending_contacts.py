"""Money lent: contacts, proof documents and reminders (schema and models)."""

import uuid

from sqlalchemy import select

from app.core.config import settings
from app.db.rls import HOUSEHOLD_SCOPED_TABLES
from app.models.lending import Lending
from tests.integration.helpers import API, book, make_org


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
