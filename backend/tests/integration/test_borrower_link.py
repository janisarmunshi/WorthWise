"""Money lent: the borrower's public link (no sign-in, an HMAC token)."""

import uuid

from app.core.config import settings
from app.services import lending_reminders as lr
from tests.integration.helpers import API, book, make_org
from tests.integration.test_lendings import _lend

GONE = {"detail": "this link is not valid any more"}
KEYS = {"lender", "person", "currency", "owed", "due_on", "reminders_on", "stopped", "whatsapp_available", "whatsapp_agreed"}


async def _loan(client, **extra):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com", contact_phone="+442079460958", **extra)
    return own, ln


def _token(ln, version=0):
    return lr.borrower_token(uuid.UUID(ln["id"]), version)


async def test_borrower_sees_only_the_facts(env):
    client, _, _ = env
    own, ln = await _loan(client, due_on="2026-12-30")
    r = await client.get(f"{API}/borrower/{_token(ln)}")
    assert r.status_code == 200, r.text
    got = r.json()
    assert set(got) == KEYS
    assert got["person"] == "Ravi" and got["currency"] == "USD" and got["owed"] == "1000.00"
    assert got["due_on"] == "2026-12-30" and got["stopped"] is False and got["reminders_on"] is False
    assert got["whatsapp_available"] is False and got["whatsapp_agreed"] is False
    assert got["lender"]


async def test_stop_is_a_post_and_sticks(env):
    client, _, _ = env
    own, ln = await _loan(client)
    t = _token(ln)
    for _ in range(2):
        assert (await client.get(f"{API}/borrower/{t}")).json()["stopped"] is False
    r = await client.post(f"{API}/borrower/{t}/stop")
    assert r.status_code == 200, r.text
    assert r.json()["stopped"] is True and set(r.json()) == KEYS
    assert (await client.post(f"{API}/borrower/{t}/stop")).json()["stopped"] is True
    assert (await client.get(f"{API}/borrower/{t}")).json()["stopped"] is True
    detail = (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()
    assert detail["stopped"] is True


async def test_old_and_bad_tokens_are_404(env):
    client, _, _ = env
    own, ln = await _loan(client)
    old = _token(ln)
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"contact_email": "new@example.com"}, headers=own)
    assert r.status_code == 200, r.text
    valid_new = _token(ln, 1)
    assert (await client.get(f"{API}/borrower/{valid_new}")).status_code == 200
    first_hmac = valid_new.split(".", 1)[1]
    bad = [old, "garbage", ln["id"], f"{uuid.uuid4()}.{first_hmac}", "not-a-uuid.abc", f"{ln['id']}.", ".abc", f"{ln['id']}.{first_hmac}x", "%00.%00"]
    for t in bad:
        for method in ("get", "post_stop", "post_whatsapp"):
            if method == "get":
                r = await client.get(f"{API}/borrower/{t}")
            else:
                r = await client.post(f"{API}/borrower/{t}/{method.split('_')[1]}")
            assert r.status_code == 404 and r.json() == GONE, (t, method, r.status_code, r.text)
    # a bad link never stopped anything
    assert (await client.get(f"{API}/borrower/{valid_new}")).json()["stopped"] is False


async def test_whatsapp_consent_404_while_switched_off(env, monkeypatch):
    client, _, _ = env
    own, ln = await _loan(client)
    t = _token(ln)
    r = await client.post(f"{API}/borrower/{t}/whatsapp")
    assert r.status_code == 404 and r.json() == GONE
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    got = (await client.get(f"{API}/borrower/{t}")).json()
    assert got["whatsapp_available"] is True and got["whatsapp_agreed"] is False
    r = await client.post(f"{API}/borrower/{t}/whatsapp")
    assert r.status_code == 200, r.text
    assert r.json()["whatsapp_agreed"] is True and set(r.json()) == KEYS
    detail = (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()
    assert detail["whatsapp_agreed"] is True


async def test_whatsapp_consent_404_without_a_phone(env, monkeypatch):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b, contact_email="ravi@example.com")
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    r = await client.post(f"{API}/borrower/{_token(ln)}/whatsapp")
    assert r.status_code == 404 and r.json() == GONE
