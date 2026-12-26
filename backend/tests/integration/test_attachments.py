"""Receipt attachments: private storage, magic-byte validation, project-scoped access."""

from __future__ import annotations

import uuid

import pytest

from app.core.config import settings
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


@pytest.fixture(autouse=True)
def _dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "attachment_dir", str(tmp_path))
    return tmp_path


async def _setup(client):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    accounts = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    return org, own, project, accounts


def _body(project, acc, status="posted"):
    return {
        "project_id": project, "date": "2026-03-01", "currency": "INR", "status": status,
        "description": "x",
        "lines": [
            {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "100"},
            {"account_id": acc["1110"]["id"], "direction": "credit", "amount": "100"},
        ],
    }


async def _txn(client, own, project, acc, status="posted"):
    r = await client.post(f"{API}/transactions", json=_body(project, acc, status), headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def _upload(client, headers, txn_id, content=PDF, name="r.pdf", ctype="application/pdf"):
    return await client.post(
        f"{API}/transactions/{txn_id}/attachment",
        files={"file": (name, content, ctype)}, headers=headers,
    )


async def test_upload_and_download_pdf(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    r = await _upload(client, own, t["id"])
    assert r.status_code == 200, r.text
    assert r.json()["has_attachment"] is True and r.json()["attachment_name"] == "r.pdf"
    g = await client.get(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert g.status_code == 200 and g.content == PDF
    assert g.headers["content-type"] == "application/pdf"
    assert g.headers["x-content-type-options"] == "nosniff"
    assert 'filename="r.pdf"' in g.headers["content-disposition"]
    # replace, then delete (unlink only)
    assert (await _upload(client, own, t["id"], PNG, "a.png", "image/png")).status_code == 200
    g = await client.get(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert g.content == PNG and g.headers["content-type"] == "image/png"
    d = await client.delete(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert d.status_code == 200 and d.json()["has_attachment"] is False
    assert (await client.get(f"{API}/transactions/{t['id']}/attachment", headers=own)
            ).status_code == 404


async def test_rejects_wrong_type_and_size(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    r = await _upload(client, own, t["id"], b"MZ\x90\x00evil", "evil.exe", "image/png")
    assert r.status_code == 415
    big = PDF + b"0" * (settings.attachment_max_bytes + 1 - len(PDF))
    assert len(big) == settings.attachment_max_bytes + 1
    assert (await _upload(client, own, t["id"], big)).status_code == 413
    v = await _txn(client, own, project, acc)
    await client.post(f"{API}/transactions/{v['id']}/void", json={"reason": "x"}, headers=own)
    assert (await _upload(client, own, v["id"])).status_code == 409


async def test_cross_household_and_project_404(env):
    client, _, _ = env
    org, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    assert (await _upload(client, own, t["id"])).status_code == 200
    other = auth(dev("other", uuid.uuid4(), "owner"))
    await client.post(f"{API}/projects", json={"name": "Q"}, headers=other)
    url = f"{API}/transactions/{t['id']}/attachment"
    assert (await client.get(url, headers=other)).status_code == 404
    assert (await _upload(client, other, t["id"])).status_code == 404
    assert (await client.delete(url, headers=other)).status_code == 404
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=["transaction.create"]))
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    assert (await client.get(url, headers=ed)).status_code == 404
    assert (await _upload(client, ed, t["id"])).status_code == 404


async def test_filename_traversal_is_harmless(env, _dir):
    client, _, _ = env
    org, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    r = await _upload(client, own, t["id"], PDF, "../../evil.pdf")
    assert r.status_code == 200, r.text
    files = [p for p in _dir.rglob("*") if p.is_file()]
    assert len(files) == 1 and files[0].parent.parent == _dir
    assert "evil" not in files[0].name and ".." not in str(files[0].relative_to(_dir))
    g = await client.get(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert "/" not in g.headers["content-disposition"].split("filename=")[1]
    assert g.content == PDF


async def test_correct_keeps_attachment(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    await _upload(client, own, t["id"])
    r = await client.post(f"{API}/transactions/{t['id']}/correct",
                          json=_body(project, acc), headers=own)
    assert r.status_code == 201, r.text
    assert r.json()["has_attachment"] is True
    g = await client.get(f"{API}/transactions/{r.json()['id']}/attachment", headers=own)
    assert g.status_code == 200 and g.content == PDF


async def test_locked_or_void_entries_refuse_attachment_changes(env):
    """Ruling R13: upload and delete are 409 on void entries and on/before the lock date."""
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)  # dated 2026-03-01
    url = f"{API}/transactions/{t['id']}/attachment"
    assert (await _upload(client, own, t["id"])).status_code == 200
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": "2026-03-01"}, headers=own
    )
    assert r.status_code == 200, r.text
    r = await _upload(client, own, t["id"], PNG, "b.png", "image/png")
    assert r.status_code == 409 and "locked" in r.json()["detail"], r.text
    r = await client.delete(url, headers=own)
    assert r.status_code == 409 and "locked" in r.json()["detail"], r.text
    assert (await client.get(url, headers=own)).content == PDF  # unchanged
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": None}, headers=own
    )
    assert r.status_code == 200, r.text

    r = await client.post(f"{API}/transactions/{t['id']}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 200, r.text
    r = await client.delete(url, headers=own)
    assert r.status_code == 409 and "void" in r.json()["detail"], r.text
    assert (await _upload(client, own, t["id"])).status_code == 409


async def test_attachment_audit_records_storage_key(env):
    client, _, _ = env
    _, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    assert (await _upload(client, own, t["id"])).status_code == 200
    r = await client.delete(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert r.status_code == 200, r.text
    hist = (await client.get(f"{API}/transactions/{t['id']}/history", headers=own)).json()
    by = {h["action"]: h["details"] for h in hist}
    key = by["txn.attachment"]["key"]
    assert key and by["txn.attachment_remove"]["key"] == key


# --- served safely, whatever the stored record says (security audit 2026-12-27) -----------------------------

async def _set_attachment(sys_sessions, txn_id, **fields):
    from sqlalchemy import text

    sets = ", ".join(f"{k} = :{k}" for k in fields)
    async with sys_sessions() as s:
        await s.execute(text(f"UPDATE transaction SET {sets} WHERE id = :id"), {"id": txn_id, **fields})
        await s.commit()


async def test_the_type_comes_from_the_file_not_the_record(env):
    client, sys_sessions, _ = env
    _, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    assert (await _upload(client, own, t["id"])).status_code == 200
    await _set_attachment(sys_sessions, t["id"], attachment_type="text/html")
    g = await client.get(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert g.status_code == 200 and g.headers["content-type"] == "application/pdf"


async def test_a_file_that_is_not_an_image_or_pdf_only_downloads(env, _dir):
    client, sys_sessions, _ = env
    org, own, project, acc = await _setup(client)
    t = await _txn(client, own, project, acc)
    assert (await _upload(client, own, t["id"])).status_code == 200
    from sqlalchemy import text

    async with sys_sessions() as sx:
        stored = (await sx.execute(text("SELECT attachment_url FROM transaction WHERE id = :id"), {"id": t["id"]})).scalar_one()
    key = f"{stored.split('/')[0]}/{uuid.uuid4().hex}.png"
    (_dir / key).write_bytes(b"<html><script>alert(1)</script></html>")
    await _set_attachment(sys_sessions, t["id"], attachment_url=key, attachment_type="image/png")
    g = await client.get(f"{API}/transactions/{t['id']}/attachment", headers=own)
    assert g.status_code == 200
    assert g.headers["content-type"] == "application/octet-stream"
    assert g.headers["content-disposition"].startswith("attachment;")


async def test_a_key_from_another_organisation_is_refused(env):
    client, sys_sessions, _ = env
    _, own, project, acc = await _setup(client)
    theirs = await _txn(client, own, project, acc)
    assert (await _upload(client, own, theirs["id"])).status_code == 200
    key = (await sys_sessions().execute(__import__("sqlalchemy").text(
        "SELECT attachment_url FROM transaction WHERE id = :id"), {"id": theirs["id"]})).scalar_one()
    _, me, my_project, my_acc = await _setup(client)
    mine = await _txn(client, me, my_project, my_acc)
    await _set_attachment(sys_sessions, mine["id"], attachment_url=key, attachment_type="application/pdf")
    assert (await client.get(f"{API}/transactions/{mine['id']}/attachment", headers=me)).status_code == 404
