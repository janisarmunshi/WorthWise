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


# --- final review fixes ------------------------------------------------------------------------


async def test_stop_is_offered_whatever_the_method(env):
    """F3: an automatic loan says reminders are on; a manual loan can be stopped too."""
    client, _, _ = env
    _, auto = await _loan(client, due_on="2026-12-30", reminder_mode="auto")
    assert (await client.get(f"{API}/borrower/{_token(auto)}")).json()["reminders_on"] is True
    own, manual = await _loan(client)
    assert (await client.get(f"{API}/borrower/{_token(manual)}")).json()["reminders_on"] is False
    r = await client.post(f"{API}/borrower/{_token(manual)}/stop")
    assert r.status_code == 200 and r.json()["stopped"] is True and r.json()["reminders_on"] is False
    assert (await client.get(f"{API}/lendings/{manual['id']}", headers=own)).json()["stopped"] is True


async def test_closed_organization_link_is_404(env):
    """F11: a loan of an inactive household is not found by its link."""
    from sqlalchemy import update

    from app.models.household import Household
    from app.models.lending import Lending

    client, sys_sessions, _ = env
    _, ln = await _loan(client)
    t = _token(ln)
    assert (await client.get(f"{API}/borrower/{t}")).status_code == 200
    async with sys_sessions() as s:
        hh = (await s.get(Lending, uuid.UUID(ln["id"]))).household_id
        await s.execute(update(Household).where(Household.id == hh).values(is_active=False))
        await s.commit()
    assert await lr.find_by_token(t) is None
    r = await client.get(f"{API}/borrower/{t}")
    assert r.status_code == 404 and r.json() == GONE
    r = await client.post(f"{API}/borrower/{t}/stop")
    assert r.status_code == 404 and r.json() == GONE


async def test_token_of_one_loan_with_another_loans_id_is_404(env):
    """F12: the HMAC of loan A carried with the id of a real loan B."""
    client, _, _ = env
    own, a = await _loan(client)
    b = await _lend(client, own, await book(client, own, name="Other"), contact_email="b@example.com")
    mac_a = _token(a).split(".", 1)[1]
    for t in (f"{b['id']}.{mac_a}",):
        assert (await client.get(f"{API}/borrower/{t}")).status_code == 404
        assert (await client.post(f"{API}/borrower/{t}/stop")).status_code == 404
    assert (await client.get(f"{API}/borrower/{_token(b)}")).json()["stopped"] is False


async def test_owed_is_never_negative(env):
    """F13: more came back than was lent (recorded outside the checks): the borrower sees 0."""
    from datetime import date
    from decimal import Decimal

    from app.models.lending import REPAY, Lending, LendingEntry

    client, sys_sessions, _ = env
    _, ln = await _loan(client)
    async with sys_sessions() as s:
        row = await s.get(Lending, uuid.UUID(ln["id"]))
        s.add(LendingEntry(household_id=row.household_id, lending_id=row.id, on=date(2026, 6, 2), kind=REPAY,
                           principal=Decimal("1500"), interest=Decimal(0)))
        await s.commit()
    assert (await client.get(f"{API}/borrower/{_token(ln)}")).json()["owed"] == "0.00"


# --- reminders to people who owe you: links work on the account's reminder setup ------------------


def _formula(label: bytes, subject_id, version: int) -> str:
    """A stop token built by hand, the way links were (and are) made, so the test does not lean on the code."""
    import base64
    import hashlib
    import hmac

    from app.core.crypto import derive_key

    raw = hmac.new(derive_key(label), f"{subject_id}:{version}".encode(), hashlib.sha256).digest()
    return f"{subject_id}.{base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')}"


async def _setup_row(sys_sessions, account_id):
    from sqlalchemy import select

    from app.models.debtor import Debtor

    async with sys_sessions() as s:
        return (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(str(account_id))))).scalar_one()


async def test_old_loan_link_still_stops(env):
    """A link in an email sent before the upgrade (the loan id, the old label) still stops the reminders."""
    client, sys_sessions, _ = env
    own, ln = await _loan(client, due_on="2026-12-30", reminder_mode="auto")
    t = _formula(b"worthwise-borrower-link", ln["id"], 0)
    r = await client.get(f"{API}/borrower/{t}")
    assert r.status_code == 200, r.text
    assert r.json()["reminders_on"] is True and r.json()["person"] == "Ravi"
    r = await client.post(f"{API}/borrower/{t}/stop")
    assert r.status_code == 200, r.text
    assert r.json()["stopped"] is True and r.json()["reminders_on"] is False
    d = await _setup_row(sys_sessions, ln["account_id"])
    assert "ravi@example.com" in d.stops
    detail = (await client.get(f"{API}/lendings/{ln['id']}", headers=own)).json()
    assert detail["stopped"] is True and detail["next_reminder_on"] is None


async def test_rent_account_link_stops(env):
    """A tenant's link names the tenant and the sender, never the account; stopping it stops the setup."""
    from tests.integration.test_debt_setup import _rent, _setup, _url

    client, sys_sessions, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b)
    r = await client.put(_url(acc), headers=own, json=_setup(name="Kofi Mensah"))
    assert r.status_code == 200, r.text
    d = await _setup_row(sys_sessions, acc)
    t = _formula(b"countpanda-debtor-link", d.id, d.link_version)
    assert lr.debtor_token(d.id, d.link_version) == t
    r = await client.get(f"{API}/borrower/{t}")
    assert r.status_code == 200, r.text
    got = r.json()
    assert set(got) == KEYS
    assert got["person"] == "Kofi Mensah" and got["lender"] and got["currency"] == "USD"
    assert got["owed"] == "100.00" and got["reminders_on"] is True and got["stopped"] is False
    assert "Rent: Kofi" not in r.text
    # the loan formula over the setup's id is not a link
    assert (await client.get(f"{API}/borrower/{lr.borrower_token(d.id, d.link_version)}")).status_code == 404
    r = await client.post(f"{API}/borrower/{t}/stop")
    assert r.status_code == 200, r.text
    assert r.json()["stopped"] is True and r.json()["reminders_on"] is False
    assert "kofi@example.com" in (await _setup_row(sys_sessions, acc)).stops
    assert (await client.get(_url(acc), headers=own)).json()["stopped"] is True
    # a new address retires the link
    r = await client.put(_url(acc), headers=own, json=_setup(name="Kofi Mensah", email="kofi2@example.com"))
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/borrower/{t}")).status_code == 404


async def test_mixed_currency_account_page_names_no_amount(env):
    """Entries in more than one currency: nothing is converted, so the page shows no amount at all
    (never 0.00, which would read as paid)."""
    from tests.integration.helpers import add_rate
    from tests.integration.test_debt_setup import _rent, _setup, _url

    client, sys_sessions, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    acc = await _rent(client, own, b, primary=None)
    r = await client.put(_url(acc), headers=own, json=_setup(enabled=False))
    assert r.status_code == 200, r.text
    await add_rate(client, own, "EUR", "USD", "1.1", "2026-11-02")
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": "2026-11-02", "currency": "EUR", "status": "posted",
        "lines": [{"account_id": acc, "direction": "debit", "amount": "50"},
                  {"account_id": b["income"], "direction": "credit", "amount": "50"}]})
    assert r.status_code == 201, r.text
    d = await _setup_row(sys_sessions, acc)
    r = await client.get(f"{API}/borrower/{lr.debtor_token(d.id, d.link_version)}")
    assert r.status_code == 200, r.text
    got = r.json()
    assert set(got) == KEYS and got["owed"] is None and got["currency"] is None and got["due_on"] is None
