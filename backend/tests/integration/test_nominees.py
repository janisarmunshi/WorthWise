"""Nominee access: named by an owner, accepted from the emailed link, opened after the waiting period
(on request or after owner inactivity), read-only, closed by refusing or removing.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from app.services import mailer
from app.services.nominees import run_due
from tests.integration.helpers import API, TEST_DB_URL, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage",
         "vault.read", "vault.manage", "transaction.view_shadow", "budget.manage"]


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


async def _world(client):
    """An owner with a project and one entry, and a nominee with their own organization."""
    org = uuid.uuid4()
    owner_sub = f"own-{uuid.uuid4().hex[:6]}"
    own = auth(signed(owner_sub, org_id=org, org_role="owner", permissions=OWNER))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=own)).json()["id"]
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": project, "date": date(2026, 12, 1).isoformat(), "currency": "INR", "status": "posted",
        "lines": [{"account_id": codes["5300"], "direction": "debit", "amount": "40"},
                  {"account_id": codes["1110"], "direction": "credit", "amount": "40"}]})
    assert r.status_code == 201, r.text
    nom_sub = f"nom-{uuid.uuid4().hex[:6]}"
    nom = auth(signed(nom_sub, org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    await set_org_currency(client, nom)
    return org, owner_sub, own, nom_sub, nom, project, codes


def _token(mails, email):
    body = next(b for to, _s, b in mails if to == email and "nominee?token=" in b)
    return re.search(r"nominee\?token=([A-Za-z0-9_-]+)", body).group(1)


async def _nominate(client, own, nom, nom_sub, mails, **extra):
    email = f"{nom_sub}@example.com"
    r = await client.post(f"{API}/nominees", json={"email": email, **extra}, headers=own)
    assert r.status_code == 201, r.text
    acc = await client.post(f"{API}/nominations/accept", json={"token": _token(mails, email)}, headers=nom)
    assert acc.status_code == 200, acc.text
    return r.json()["id"], acc.json()


async def test_only_owners_name_nominees(env, mails):
    client, _, _ = env
    org, _, own, *_ = await _world(client)
    editor = auth(signed(f"ed-{uuid.uuid4().hex[:6]}", org_id=org, org_role="editor", permissions=["transaction.create"]))
    r = await client.post(f"{API}/nominees", json={"email": "x@example.com"}, headers=editor)
    assert r.status_code == 403
    bad = await client.post(f"{API}/nominees", json={"email": "y@example.com", "wait_days": 3}, headers=own)
    assert bad.status_code == 422


async def test_accept_binds_once_and_only_from_the_link(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    email = f"{nom_sub}@example.com"
    await client.post(f"{API}/nominees", json={"email": email}, headers=own)
    token = _token(mails, email)
    assert (await client.post(f"{API}/nominations/accept", json={"token": token}, headers=nom)).json()["status"] == "ready"
    other = auth(signed(f"oth-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    assert (await client.post(f"{API}/nominations/accept", json={"token": token}, headers=other)).status_code == 404
    mine = (await client.get(f"{API}/nominations", headers=nom)).json()
    assert [(m["org_id"], m["status"]) for m in mine] == [(str(org), "ready")]


async def test_request_waits_then_opens_read_only(env, mails):
    client, _, _ = env
    org, owner_sub, own, nom_sub, nom, project, codes = await _world(client)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, wait_days=7)
    view = {**nom, "X-Nominee-For": str(org)}
    assert (await client.get(f"{API}/projects", headers=view)).status_code == 403  # not open yet

    r = await client.post(f"{API}/nominations/{nominee_id}/request", headers=nom)
    assert r.status_code == 200 and r.json()["status"] == "requested"
    opens = datetime.fromisoformat(r.json()["opens_at"])
    assert timedelta(days=6, hours=23) < opens - datetime.now(UTC) <= timedelta(days=7)
    assert any(to == f"{owner_sub}@example.com" and "opens on" in s for to, s, _b in mails)

    assert await run_due(datetime.now(UTC)) == 0  # waiting period still running
    await run_due(opens + timedelta(seconds=1))
    assert any(to == f"{nom_sub}@example.com" and "is open" in s for to, s, _b in mails)

    # reads: projects, entries, reports, settings
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=view)).json()] == ["Home"]
    assert (await client.get(f"{API}/transactions", headers=view)).status_code == 200
    assert (await client.get(f"{API}/households/current/settings", headers=view)).status_code == 200
    # every change is refused
    entry = {"project_id": project, "date": "2026-12-02", "currency": "INR", "status": "posted",
             "lines": [{"account_id": codes["5300"], "direction": "debit", "amount": "1"},
                       {"account_id": codes["1110"], "direction": "credit", "amount": "1"}]}
    assert (await client.post(f"{API}/transactions", json=entry, headers=view)).status_code == 403
    assert (await client.post(f"{API}/projects", json={"name": "X"}, headers=view)).status_code == 403
    assert (await client.post(f"{API}/accounts", json={"name": "X", "parent_account_id": codes["5000"]}, headers=view)).status_code == 403
    assert (await client.get(f"{API}/nominees", headers=view)).status_code == 403
    assert (await client.post(f"{API}/vaults", json={"name": "x", "value": "y"}, headers=view)).status_code == 403
    # without the header the nominee is simply in their own organization
    assert (await client.get(f"{API}/projects", headers=nom)).json() == []


async def test_refusing_or_removing_closes_access(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, wait_days=1)
    view = {**nom, "X-Nominee-For": str(org)}
    opens = datetime.fromisoformat((await client.post(f"{API}/nominations/{nominee_id}/request", headers=nom)).json()["opens_at"])
    await run_due(opens + timedelta(seconds=1))
    assert (await client.get(f"{API}/projects", headers=view)).status_code == 200
    r = await client.post(f"{API}/nominees/{nominee_id}/refuse", headers=own)
    assert r.status_code == 200 and r.json()["status"] == "ready"
    assert (await client.get(f"{API}/projects", headers=view)).status_code == 403
    assert (await client.delete(f"{API}/nominees/{nominee_id}", headers=own)).status_code == 204
    assert (await client.get(f"{API}/nominations", headers=nom)).json() == []


async def test_inactivity_warns_and_an_owner_visit_cancels(env, mails):
    client, sysdb, _ = env
    org, owner_sub, own, nom_sub, nom, *_ = await _world(client)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, wait_days=7, inactivity_days=30)
    async with sysdb() as s:
        await s.execute(text("UPDATE app_user SET last_seen_at = now() - interval '40 days' WHERE auth_subject = :s"), {"s": owner_sub})
        await s.commit()
    now = datetime.now(UTC)
    await run_due(now)
    listed = {n["id"]: n for n in (await client.get(f"{API}/nominees", headers=own)).json()}
    # the owner's own request above stamped last_seen_at again, so the next pass cancels the wait
    assert listed[nominee_id]["status"] in ("requested", "ready")
    assert any(to == f"{owner_sub}@example.com" and "opens on" in s for to, s, _b in mails)
    await run_due(now + timedelta(days=8))
    listed = {n["id"]: n for n in (await client.get(f"{API}/nominees", headers=own)).json()}
    assert listed[nominee_id]["status"] == "ready"
    assert not any(to == f"{nom_sub}@example.com" and "is open" in s for to, s, _b in mails)


async def test_inactivity_opens_when_the_owner_stays_away(env, mails):
    client, sysdb, _ = env
    org, owner_sub, own, nom_sub, nom, *_ = await _world(client)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, wait_days=1, inactivity_days=30)
    async with sysdb() as s:
        await s.execute(text("UPDATE app_user SET last_seen_at = now() - interval '40 days' WHERE auth_subject = :s"), {"s": owner_sub})
        await s.commit()
    now = datetime.now(UTC)
    await run_due(now)
    await run_due(now + timedelta(days=2))
    assert (await client.get(f"{API}/projects", headers={**nom, "X-Nominee-For": str(org)})).status_code == 200


async def test_header_for_an_organization_you_are_not_nominee_of(env, mails):
    client, _, _ = env
    org, *_ = await _world(client)
    stranger = auth(signed(f"str-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    assert (await client.get(f"{API}/projects", headers={**stranger, "X-Nominee-For": str(org)})).status_code == 403
    assert (await client.get(f"{API}/projects", headers={**stranger, "X-Nominee-For": str(uuid.uuid4())})).status_code == 403


async def test_existing_nominee_defaults_to_all_projects(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails)
    row = next(n for n in (await client.get(f"{API}/nominees", headers=own)).json() if n["id"] == nominee_id)
    assert row["all_projects"] is True and row["projects"] == []


async def _two_projects(client, own):
    ids = {}
    for name in ("India", "UAE"):
        ids[name] = (await client.post(f"{API}/projects", json={"name": name}, headers=own)).json()["id"]
    return ids


async def test_owner_names_a_nominee_for_chosen_projects(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    india = (await _two_projects(client, own))["India"]
    email = f"{nom_sub}@example.com"
    r = await client.post(f"{API}/nominees", json={"email": email, "all_projects": False, "project_ids": [india]}, headers=own)
    assert r.status_code == 201 and r.json()["projects"] == [{"id": india, "name": "India"}]
    assert r.json()["all_projects"] is False
    body = next(b for to, _s, b in mails if to == email)
    assert "for India of" in body and "all projects" not in body
    bad = await client.post(f"{API}/nominees", json={"email": "z@example.com", "all_projects": False, "project_ids": []}, headers=own)
    assert bad.status_code == 422
    foreign = await client.post(
        f"{API}/nominees", json={"email": "w@example.com", "all_projects": False, "project_ids": [str(uuid.uuid4())]}, headers=own)
    assert foreign.status_code == 422
    # a project of another organization is no better than a made-up one
    other = auth(signed(f"oth-{uuid.uuid4().hex[:6]}", org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    await set_org_currency(client, other)
    theirs = (await client.post(f"{API}/projects", json={"name": "Theirs"}, headers=other)).json()["id"]
    cross = await client.post(f"{API}/nominees", json={"email": "v@example.com", "all_projects": False, "project_ids": [theirs]}, headers=own)
    assert cross.status_code == 422


async def test_default_nomination_says_all_projects(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    email = f"{nom_sub}@example.com"
    r = await client.post(f"{API}/nominees", json={"email": email}, headers=own)
    assert r.status_code == 201 and r.json()["all_projects"] is True and r.json()["projects"] == []
    assert "for all projects of" in next(b for to, _s, b in mails if to == email)


async def test_owner_changes_projects_and_emails_name_them(env, mails):
    client, _, _ = env
    org, owner_sub, own, nom_sub, nom, *_ = await _world(client)
    ids = await _two_projects(client, own)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, wait_days=1, all_projects=False, project_ids=[ids["India"]])
    editor = auth(signed(f"ed-{uuid.uuid4().hex[:6]}", org_id=org, org_role="editor", permissions=["transaction.create"]))
    body = {"all_projects": False, "project_ids": [ids["UAE"]]}
    assert (await client.patch(f"{API}/nominees/{nominee_id}", json=body, headers=editor)).status_code == 403
    r = await client.patch(f"{API}/nominees/{nominee_id}", json=body, headers=own)
    assert r.status_code == 200 and r.json()["projects"] == [{"id": ids["UAE"], "name": "UAE"}]
    assert (await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": []}, headers=own)).status_code == 422
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": True, "project_ids": []}, headers=own)
    assert r.json()["all_projects"] is True and r.json()["projects"] == []
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": [ids["India"], ids["UAE"]]}, headers=own)
    assert [p["name"] for p in r.json()["projects"]] == ["India", "UAE"]
    listed = next(n for n in (await client.get(f"{API}/nominees", headers=own)).json() if n["id"] == nominee_id)
    assert [p["name"] for p in listed["projects"]] == ["India", "UAE"]

    req = await client.post(f"{API}/nominations/{nominee_id}/request", headers=nom)
    assert req.json()["project_names"] == ["India", "UAE"]
    assert any(to == f"{owner_sub}@example.com" and "India, UAE" in b for to, _s, b in mails)
    await run_due(datetime.fromisoformat(req.json()["opens_at"]) + timedelta(seconds=1))
    assert any(to == f"{nom_sub}@example.com" and "is open" in s and "India, UAE" in b for to, s, b in mails)


async def test_nominee_sees_the_project_names_before_handover(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    india = (await _two_projects(client, own))["India"]
    _, accepted = await _nominate(client, own, nom, nom_sub, mails, all_projects=False, project_ids=[india])
    assert accepted["all_projects"] is False and accepted["project_names"] == ["India"]
    mine = (await client.get(f"{API}/nominations", headers=nom)).json()
    assert mine[0]["all_projects"] is False and mine[0]["project_names"] == ["India"]
