"""Money lent: proof documents kept with a loan."""

from app.api.v1 import lendings as lendings_api
from tests.integration.helpers import API, auth, book, make_org, signed
from tests.integration.test_lendings import _lend
from tests.integration.test_nominees import _open_nominee, _project_world, mails  # noqa: F401

PDF = b"%PDF-1.4\n%test\n"
LIMIT_TEXT = "a loan keeps up to 20 documents; remove one first"


def _file(name="note.pdf", data=PDF, ctype="application/pdf"):
    return {"file": (name, data, ctype)}


async def test_add_open_remove_document(env, monkeypatch, tmp_path):
    monkeypatch.setattr(lendings_api.att.settings, "attachment_dir", str(tmp_path))
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b)
    assert ln["documents"] == []

    r = await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file("IOU.pdf"), headers=own)
    assert r.status_code == 201, r.text
    doc = r.json()["documents"][0]
    assert set(doc) == {"id", "name", "content_type", "size", "created_at"}
    assert doc["name"] == "IOU.pdf" and doc["content_type"] == "application/pdf" and doc["size"] == len(PDF)
    assert len([p for p in tmp_path.rglob("*") if p.is_file()]) == 1

    got = await client.get(f"{API}/lendings/{ln['id']}/documents/{doc['id']}", headers=own)
    assert got.status_code == 200 and got.content == PDF
    assert got.headers["x-content-type-options"] == "nosniff"
    assert "IOU.pdf" in got.headers["content-disposition"]

    r = await client.delete(f"{API}/lendings/{ln['id']}/documents/{doc['id']}", headers=own)
    assert r.status_code == 200 and r.json()["documents"] == []
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []
    assert (await client.get(f"{API}/lendings/{ln['id']}/documents/{doc['id']}", headers=own)).status_code == 404


async def test_document_limits(env, monkeypatch, tmp_path):
    monkeypatch.setattr(lendings_api.att.settings, "attachment_dir", str(tmp_path))
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b)

    bad = await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file("notes.txt", b"hello", "text/plain"), headers=own)
    assert bad.status_code == 415  # the shared upload service refuses other types with 415, as for holdings

    for i in range(lendings_api.MAX_DOCUMENTS):
        r = await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file(f"p{i}.pdf"), headers=own)
        assert r.status_code == 201, r.text
    r = await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file("one-more.pdf"), headers=own)
    assert r.status_code == 422 and r.json()["detail"] == LIMIT_TEXT


async def test_documents_follow_project_access(env, monkeypatch, tmp_path):
    monkeypatch.setattr(lendings_api.att.settings, "attachment_dir", str(tmp_path))
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    b = await book(client, own, "Loans")
    other = (await client.post(f"{API}/projects", json={"name": "Other"}, headers=own)).json()["id"]
    ln = await _lend(client, own, b)
    r = await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file(), headers=own)
    assert r.status_code == 201, r.text
    doc = r.json()["documents"][0]["id"]

    r = await client.patch(f"{API}/members/ed/access", json={"project_access": [{"project_id": other, "access_level": "editor"}]}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/lendings/{ln['id']}/documents/{doc}", headers=ed)).status_code == 404
    assert (await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file(), headers=ed)).status_code == 404
    assert (await client.delete(f"{API}/lendings/{ln['id']}/documents/{doc}", headers=ed)).status_code == 404


async def test_nominee_reads_documents_but_cannot_add(env, mails, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(lendings_api.att.settings, "attachment_dir", str(tmp_path))
    client, _, _ = env
    w = await _project_world(client)
    india = w["India"]["project"]
    r = await client.post(f"{API}/lendings/{w['India']['lending']}/documents", files=_file(), headers=w["own"])
    assert r.status_code == 201, r.text
    doc = r.json()["documents"][0]["id"]
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[india])

    got = await client.get(f"{API}/lendings/{w['India']['lending']}/documents/{doc}", headers=view)
    assert got.status_code == 200 and got.content == PDF
    assert (await client.post(f"{API}/lendings/{w['India']['lending']}/documents", files=_file(), headers=view)).status_code == 403
    assert (await client.delete(f"{API}/lendings/{w['India']['lending']}/documents/{doc}", headers=view)).status_code == 403


async def test_a_relabelled_document_is_served_by_what_it_is(env, monkeypatch, tmp_path):
    from sqlalchemy import text

    monkeypatch.setattr(lendings_api.att.settings, "attachment_dir", str(tmp_path))
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    ln = await _lend(client, own, b)
    doc = (await client.post(f"{API}/lendings/{ln['id']}/documents", files=_file("IOU.pdf"), headers=own)).json()["documents"][0]
    async with sys_sessions() as s:
        await s.execute(text("UPDATE lending_document SET content_type = 'text/html' WHERE id = :id"), {"id": doc["id"]})
        await s.commit()
    got = await client.get(f"{API}/lendings/{ln['id']}/documents/{doc['id']}", headers=own)
    assert got.status_code == 200 and got.headers["content-type"] == "application/pdf"
