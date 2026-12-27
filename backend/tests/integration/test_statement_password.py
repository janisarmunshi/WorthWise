"""A card's statement password: saved encrypted, never shown, used to open that card's locked PDFs."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from sqlalchemy import text

from tests.fixtures.make_statements import LOCKED_PASSWORD
from tests.integration.helpers import API, EDITOR_PERMS, auth, book, make_org, signed

FIX = Path(__file__).parent.parent / "fixtures"
LOCKED = {"file": ("statement_locked.pdf", (FIX / "statement_locked.pdf").read_bytes(), "application/pdf")}


async def _card_book(client):
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    r = await client.patch(f"{API}/accounts/{b['card']}", json={"details": {"kind": "card", "due_day": 5}}, headers=own)
    assert r.status_code == 200, r.text
    return own, org, b


async def _editor(client, sysdb, org, project):
    """A member who can enter in ``project`` but cannot manage accounts."""
    sub = f"ed-{uuid.uuid4().hex[:8]}"
    h = auth(signed(sub, org_id=org, org_role="member", permissions=EDITOR_PERMS))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' "
            "FROM household_member m JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"),
            {"p": project, "s": sub})
        await s.commit()
    return h


def _form(b, **extra):
    return {"project_id": b["project"], "source_account_id": b["card"], "currency": "USD", **extra}


async def _save(client, h, card, password=LOCKED_PASSWORD):
    return await client.put(f"{API}/accounts/{card}/statement-password", json={"password": password}, headers=h)


async def _stored(sysdb, card):
    async with sysdb() as s:
        return (await s.execute(text("SELECT statement_password_enc FROM account WHERE id = :a"), {"a": card})).scalar_one()


async def test_saving_keeps_only_ciphertext_and_never_shows_it(env):
    client, sysdb, _ = env
    own, _org, b = await _card_book(client)
    r = await _save(client, own, b["card"])
    assert r.status_code == 200, r.text
    assert r.json()["has_statement_password"] is True and LOCKED_PASSWORD not in r.text
    stored = await _stored(sysdb, b["card"])
    assert stored.startswith("enc1:") and LOCKED_PASSWORD not in stored
    listed = await client.get(f"{API}/accounts", headers=own)
    assert LOCKED_PASSWORD not in listed.text and stored not in listed.text
    assert next(a for a in listed.json() if a["id"] == b["card"])["has_statement_password"] is True
    gone = await client.delete(f"{API}/accounts/{b['card']}/statement-password", headers=own)
    assert gone.status_code == 200 and gone.json()["has_statement_password"] is False
    assert await _stored(sysdb, b["card"]) is None
    async with sysdb() as s:
        rows = (await s.execute(text(
            "SELECT action, details FROM audit_log WHERE action LIKE 'account.statement_password%' ORDER BY created_at"
        ))).all()
    assert [a for a, _ in rows] == ["account.statement_password_saved", "account.statement_password_removed"]
    assert all(LOCKED_PASSWORD not in json.dumps(d) for _, d in rows)


async def test_only_a_card_takes_a_password_and_only_account_managers_set_it(env):
    client, sysdb, _ = env
    own, org, b = await _card_book(client)
    assert (await _save(client, own, b["cash"])).status_code == 400
    ed = await _editor(client, sysdb, org, b["project"])
    assert (await _save(client, ed, b["card"])).status_code == 403
    assert (await client.delete(f"{API}/accounts/{b['card']}/statement-password", headers=ed)).status_code == 403


async def test_the_saved_password_opens_the_statement(env):
    client, _, _ = env
    own, _org, b = await _card_book(client)
    assert (await _save(client, own, b["card"])).status_code == 200
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=LOCKED, headers=own)
    assert r.status_code == 200, r.text
    assert len(r.json()["rows"]) == 7


async def test_a_wrong_saved_password_asks_again_without_a_hint(env):
    client, _, _ = env
    own, _org, b = await _card_book(client)
    assert (await _save(client, own, b["card"], password="saved-but-wrong")).status_code == 200
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=LOCKED, headers=own)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "password_needed" and r.json()["detail"]["saved_wrong"] is True
    assert "saved-but-wrong" not in r.text
    typed = await client.post(f"{API}/transactions/import/preview", data=_form(b, password=LOCKED_PASSWORD),
                              files=LOCKED, headers=own)
    assert typed.status_code == 200  # a typed password wins over the saved one


async def test_save_on_this_card_needs_account_managers_and_a_password_that_works(env):
    client, sysdb, _ = env
    own, org, b = await _card_book(client)
    ed = await _editor(client, sysdb, org, b["project"])
    refused = await client.post(f"{API}/transactions/import/preview",
                                data=_form(b, password=LOCKED_PASSWORD, save_password="true"), files=LOCKED, headers=ed)
    assert refused.status_code == 403
    used_once = await client.post(f"{API}/transactions/import/preview",
                                  data=_form(b, password=LOCKED_PASSWORD), files=LOCKED, headers=ed)
    assert used_once.status_code == 200 and await _stored(sysdb, b["card"]) is None  # not kept
    wrong = await client.post(f"{API}/transactions/import/preview",
                              data=_form(b, password="nope", save_password="true"), files=LOCKED, headers=own)
    assert wrong.status_code == 409 and await _stored(sysdb, b["card"]) is None
    saved = await client.post(f"{API}/transactions/import/preview",
                              data=_form(b, password=LOCKED_PASSWORD, save_password="true"), files=LOCKED, headers=own)
    assert saved.status_code == 200 and (await _stored(sysdb, b["card"])).startswith("enc1:")


async def test_someone_who_cannot_enter_in_the_project_never_gets_the_password_used(env):
    client, sysdb, _ = env
    own, org, b = await _card_book(client)
    assert (await _save(client, own, b["card"])).status_code == 200
    other_project = (await client.post(f"{API}/projects", json={"name": "Elsewhere"}, headers=own)).json()["id"]
    outsider = await _editor(client, sysdb, org, other_project)
    r = await client.post(f"{API}/transactions/import/preview", data=_form(b), files=LOCKED, headers=outsider)
    assert r.status_code == 403 and "rows" not in r.text


async def test_a_backup_never_carries_the_password_and_a_restore_says_so(env):
    client, _, _ = env
    own, _org, b = await _card_book(client)
    assert (await _save(client, own, b["card"])).status_code == 200
    exported = await client.get(f"{API}/export/data", headers=own)
    assert exported.status_code == 200
    assert "statement_password" not in exported.text
    fresh, _ = await make_org(client, currency=None)
    files = {"file": ("backup.json", exported.content, "application/json")}
    r = await client.post(f"{API}/restore", files=files, headers=fresh)
    assert r.status_code == 200, r.text
    assert any("statement password" in note.lower() for note in r.json()["notes"])
