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
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency, signed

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
    # the owner hears too, with who and what was opened
    assert any(to == f"{owner_sub}@example.com" and "is now open" in s
               and f"{nom_sub}@example.com now has read-only access to all projects" in b for to, s, b in mails)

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


async def test_an_untold_nominee_hears_only_after_the_owner_is_away(env, mails):
    client, sysdb, _ = env
    org, owner_sub, own, nom_sub, nom, *_ = await _world(client)
    email = f"{nom_sub}@example.com"
    # not telling them needs an inactivity period, or they would never hear
    bad = await client.post(f"{API}/nominees", json={"email": email, "notify_now": False}, headers=own)
    assert bad.status_code == 422
    r = await client.post(f"{API}/nominees", json={"email": email, "notify_now": False, "inactivity_days": 30,
                                                   "wait_days": 1}, headers=own)
    assert r.status_code == 201 and r.json()["notified"] is False and r.json()["status"] == "invited"
    assert not any(to == email for to, _s, _b in mails)

    await run_due(datetime.now(UTC))  # the owner was just here: still nothing
    assert not any(to == email for to, _s, _b in mails)

    async with sysdb() as s:
        await s.execute(text("UPDATE app_user SET last_seen_at = now() - interval '40 days' WHERE auth_subject = :s"), {"s": owner_sub})
        await s.commit()
    now = datetime.now(UTC)
    await run_due(now)
    told = [b for to, _s, b in mails if to == email]
    assert len(told) == 1 and "30 days" in told[0] and "nominee?token=" in told[0]
    assert any(to == f"{owner_sub}@example.com" and "has been told" in s for to, s, _b in mails)
    await run_due(now)  # told once only
    assert len([1 for to, _s, _b in mails if to == email]) == 1

    # the emailed link works; with the owner still away, access then opens after the waiting period
    acc = await client.post(f"{API}/nominations/accept", json={"token": _token(mails, email)}, headers=nom)
    assert acc.status_code == 200 and acc.json()["status"] == "ready"
    await run_due(now)
    await run_due(now + timedelta(days=2))
    assert (await client.get(f"{API}/projects", headers={**nom, "X-Nominee-For": str(org)})).status_code == 200


async def test_owner_can_tell_an_untold_nominee_later(env, mails):
    client, _, _ = env
    _org, _o, own, nom_sub, nom, *_ = await _world(client)
    email = f"{nom_sub}@example.com"
    nid = (await client.post(f"{API}/nominees", json={"email": email, "notify_now": False, "inactivity_days": 90},
                             headers=own)).json()["id"]
    r = await client.post(f"{API}/nominees/{nid}/notify", headers=own)
    assert r.status_code == 200 and r.json()["notified"] is True
    acc = await client.post(f"{API}/nominations/accept", json={"token": _token(mails, email)}, headers=nom)
    assert acc.status_code == 200
    assert (await client.post(f"{API}/nominees/{nid}/notify", headers=own)).status_code == 409
    editor = auth(signed(f"ed-{uuid.uuid4().hex[:6]}", org_id=_org, org_role="editor", permissions=["transaction.create"]))
    assert (await client.post(f"{API}/nominees/{nid}/notify", headers=editor)).status_code == 403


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
    assert r.status_code == 201 and r.json()["projects"] == [{"id": india, "name": "India", "archived": False}]
    assert r.json()["all_projects"] is False
    body = next(b for to, _s, b in mails if to == email)
    assert "for India of" in body and "all projects" not in body
    assert "read-only access to India, including the vault items there" in body and "their vault" not in body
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
    assert r.status_code == 200 and r.json()["projects"] == [{"id": ids["UAE"], "name": "UAE", "archived": False}]
    assert (await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": []}, headers=own)).status_code == 422
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": True, "project_ids": []}, headers=own)
    assert r.json()["all_projects"] is True and r.json()["projects"] == []
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": [ids["India"], ids["UAE"]]}, headers=own)
    assert [p["name"] for p in r.json()["projects"]] == ["India", "UAE"]
    listed = next(n for n in (await client.get(f"{API}/nominees", headers=own)).json() if n["id"] == nominee_id)
    assert [p["name"] for p in listed["projects"]] == ["India", "UAE"]

    req = await client.post(f"{API}/nominations/{nominee_id}/request", headers=nom)
    assert req.json()["project_names"] == ["India", "UAE"]
    assert any(to == f"{owner_sub}@example.com" and "opens on" in s
               and "access to India, UAE of" in b and "including the vault items there" in b for to, s, b in mails)
    await run_due(datetime.fromisoformat(req.json()["opens_at"]) + timedelta(seconds=1))
    assert any(to == f"{nom_sub}@example.com" and "is open" in s and "India, UAE" in b for to, s, b in mails)
    assert any(to == f"{owner_sub}@example.com" and "is now open" in s and "access to India, UAE of" in b
               for to, s, b in mails)


async def test_nominee_sees_the_project_names_before_handover(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    india = (await _two_projects(client, own))["India"]
    _, accepted = await _nominate(client, own, nom, nom_sub, mails, all_projects=False, project_ids=[india])
    assert accepted["all_projects"] is False and accepted["project_names"] == ["India"]
    mine = (await client.get(f"{API}/nominations", headers=nom)).json()
    assert mine[0]["all_projects"] is False and mine[0]["project_names"] == ["India"]


# --- a nominee named for chosen projects reads only those -----------------------------------------
async def _open_nominee(client, own, nom, nom_sub, mails, **extra) -> dict:
    """Name ``nom`` with ``extra`` (e.g. chosen projects), request access and let it open; the headers
    that read the organization as its nominee."""
    nominee_id, accepted = await _nominate(client, own, nom, nom_sub, mails, wait_days=1, **extra)
    r = await client.post(f"{API}/nominations/{nominee_id}/request", headers=nom)
    assert r.status_code == 200, r.text
    await run_due(datetime.fromisoformat(r.json()["opens_at"]) + timedelta(seconds=1))
    return {**nom, "X-Nominee-For": accepted["org_id"]}


def _entry_in(project, codes, amount="1"):
    return {"project_id": project, "date": "2026-12-02", "currency": "INR", "status": "posted",
            "lines": [{"account_id": codes["5300"], "direction": "debit", "amount": amount},
                      {"account_id": codes["1110"], "direction": "credit", "amount": amount}]}


async def _created(response):
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _project_world(client):
    """Projects India and UAE, each with an entry, a holding, a loan, a money-lent record, a vault
    item, an instrument and a budget; plus a vault item, an instrument and a budget with no project."""
    org, owner_sub, _, nom_sub, nom, _home, codes = await _world(client)
    own = auth(signed(owner_sub, org_id=org, org_role="owner", permissions=[*OWNER, "instrument.manage"]))
    projects = await _two_projects(client, own)
    loan_acc = await _created(await client.post(f"{API}/accounts", json={"name": "Car loan", "parent_account_id": codes["2200"]}, headers=own))
    interest = await _created(await client.post(f"{API}/accounts", json={"name": "Car loan interest", "parent_account_id": codes["5700"]}, headers=own))
    w = {"org": org, "own": own, "nom": nom, "nom_sub": nom_sub, "codes": codes}
    for name, amount in (("India", "40"), ("UAE", "70")):
        p = projects[name]
        post = lambda url, body: client.post(f"{API}{url}", json=body, headers=own)  # noqa: E731
        w[name] = {
            "project": p,
            "txn": await _created(await post("/transactions", _entry_in(p, codes, amount))),
            "holding": await _created(await post("/holdings", {"name": f"{name} gold", "kind": "gold", "project_id": p, "currency": "INR"})),
            "loan": await _created(await post("/loans", {
                "name": f"{name} car", "lender": "HDFC", "project_id": p, "currency": "INR", "principal": "12000",
                "annual_rate": "12", "tenure_months": 12, "first_due": "2027-01-05", "loan_account_id": loan_acc,
                "interest_account_id": interest, "pay_account_id": codes["1120"]})),
            "lending": await _created(await post("/lendings", {
                "person": f"{name} friend", "project_id": p, "currency": "INR", "lent_on": "2026-06-01",
                "amount": "1000", "pay_account_id": codes["1120"]})),
            "vault": await _created(await post("/vaults", {"name": f"{name} bank", "value": f"secret-{name}", "project_id": p})),
            "instrument": await _created(await post("/instruments", {"project_id": p, "name": f"{name} policy", "kind": "insurance", "currency": "INR", "amount": 10})),
            "budget": await _created(await post("/budgets", {"project_id": p, "name": f"{name} budget", "period": "2026-12", "limit_amount": 100})),
        }
    w["org_vault"] = await _created(await client.post(f"{API}/vaults", json={"name": "Email", "value": "secret-org"}, headers=own))
    w["org_instrument"] = await _created(await client.post(
        f"{API}/instruments", json={"name": "Life cover", "kind": "insurance", "currency": "INR", "amount": 5}, headers=own))
    w["org_budget"] = await _created(await client.post(
        f"{API}/budgets", json={"name": "Household", "kind": "household", "period": "2026-12", "limit_amount": 500}, headers=own))
    return w


def _ids(response):
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()}


def _fresh(nom_sub, org):
    """The nominee just after typing their password (revealing a secret needs that)."""
    return {**auth(dev(nom_sub, uuid.uuid4(), "owner")), "X-Nominee-For": str(org)}


async def test_project_nominee_sees_only_their_projects(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    india = w["India"]["project"]
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[india])
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=view)).json()] == ["India"]
    assert {t["project_id"] for t in (await client.get(f"{API}/transactions", headers=view)).json()} == {india}
    assert [h["name"] for h in (await client.get(f"{API}/holdings", headers=view)).json()] == ["India gold"]
    assert [ln["person"] for ln in (await client.get(f"{API}/lendings", headers=view)).json()] == ["India friend"]
    # the nominee's profit and loss is exactly the owner's for India alone
    span = {"date_to": "2026-12-31"}
    theirs = await client.get(f"{API}/reports/profit-loss", params=span, headers=view)
    owners_india = await client.get(f"{API}/reports/profit-loss", params={**span, "project_ids": [india]}, headers=w["own"])
    owners_all = await client.get(f"{API}/reports/profit-loss", params=span, headers=w["own"])
    assert theirs.status_code == owners_india.status_code == 200, theirs.text
    assert theirs.json() == owners_india.json() and theirs.json() != owners_all.json()
    # like any member limited to some projects, no whole-organization balance report
    assert (await client.get(f"{API}/reports/balance-sheet", params=span, headers=view)).status_code == 403


async def test_owner_moving_an_open_nominee_to_other_projects_takes_effect(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[w["India"]["project"]])
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=view)).json()] == ["India"]
    nominee_id = next(n["id"] for n in (await client.get(f"{API}/nominees", headers=w["own"])).json())
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": [w["UAE"]["project"]]}, headers=w["own"])
    assert r.status_code == 200, r.text
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=view)).json()] == ["UAE"]


async def test_project_nominee_cannot_read_other_projects(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[w["India"]["project"]])
    fresh = _fresh(w["nom_sub"], w["org"])
    for name, expected in (("India", 200), ("UAE", 404)):
        items = w[name]
        for url in (f"/transactions/{items['txn']}", f"/holdings/{items['holding']}", f"/loans/{items['loan']}",
                    f"/lendings/{items['lending']}"):
            assert (await client.get(f"{API}{url}", headers=view)).status_code == expected, (name, url)
        reveal = await client.post(f"{API}/vaults/{items['vault']}/reveal", headers=fresh)
        assert reveal.status_code == expected, (name, reveal.text)
    assert (await client.post(f"{API}/vaults/{w['India']['vault']}/reveal", headers=fresh)).json()["value"] == "secret-India"
    assert _ids(await client.get(f"{API}/loans", headers=view)) == {w["India"]["loan"]}


async def test_org_wide_items_only_for_all_projects_nominees(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    project_view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[w["India"]["project"]])
    india = w["India"]
    assert _ids(await client.get(f"{API}/vaults", headers=project_view)) == {india["vault"]}
    assert _ids(await client.get(f"{API}/instruments", headers=project_view)) == {india["instrument"]}
    assert _ids(await client.get(f"{API}/budgets", headers=project_view)) == {india["budget"]}
    reveal = await client.post(f"{API}/vaults/{w['org_vault']}/reveal", headers=_fresh(w["nom_sub"], w["org"]))
    assert reveal.status_code == 404, reveal.text
    # envelope allocations belong to the whole organization
    month = {"period": "2026-12"}
    put = await client.put(f"{API}/category-budgets/{w['codes']['5300']}", params=month, json={"allocated": "300"}, headers=w["own"])
    assert put.status_code == 200, put.text
    assert (await client.get(f"{API}/category-budgets", params=month, headers=project_view)).json() == []
    summary = await client.get(f"{API}/budget-summary", params=month, headers=project_view)
    assert summary.status_code == 403 and summary.json()["detail"] == "budget summary requires access to all projects"
    # the owner is unchanged
    owners = {e["account_code"]: e for e in (await client.get(f"{API}/category-budgets", params=month, headers=w["own"])).json()}
    assert float(owners["5300"]["allocated"]) == 300
    assert (await client.get(f"{API}/budget-summary", params=month, headers=w["own"])).status_code == 200

    all_sub = f"all-{uuid.uuid4().hex[:6]}"
    all_nom = auth(signed(all_sub, org_id=uuid.uuid4(), org_role="owner", permissions=OWNER))
    await set_org_currency(client, all_nom)
    all_view = await _open_nominee(client, w["own"], all_nom, all_sub, mails)
    everything = {w["India"]["vault"], w["UAE"]["vault"], w["org_vault"]}
    assert _ids(await client.get(f"{API}/vaults", headers=all_view)) == everything
    assert w["org_instrument"] in _ids(await client.get(f"{API}/instruments", headers=all_view))
    assert w["org_budget"] in _ids(await client.get(f"{API}/budgets", headers=all_view))
    assert _ids(await client.get(f"{API}/loans", headers=all_view)) == {w["India"]["loan"], w["UAE"]["loan"]}
    reveal = await client.post(f"{API}/vaults/{w['org_vault']}/reveal", headers=_fresh(all_sub, w["org"]))
    assert reveal.status_code == 200 and reveal.json()["value"] == "secret-org"
    theirs = {e["account_code"]: e for e in (await client.get(f"{API}/category-budgets", params=month, headers=all_view)).json()}
    assert float(theirs["5300"]["allocated"]) == 300
    all_summary = await client.get(f"{API}/budget-summary", params=month, headers=all_view)
    assert all_summary.status_code == 200, all_summary.text
    owner_summary = await client.get(f"{API}/budget-summary", params=month, headers=w["own"])
    assert all_summary.json() == owner_summary.json()


async def test_project_nominee_cannot_write(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    india = w["India"]["project"]
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[india])
    assert (await client.post(f"{API}/transactions", json=_entry_in(india, w["codes"]), headers=view)).status_code == 403
    assert (await client.post(f"{API}/vaults", json={"name": "x", "value": "y", "project_id": india}, headers=view)).status_code == 403
    r = await client.post(f"{API}/lendings/{w['India']['lending']}/entries", json={"kind": "repay", "on": "2026-12-02", "principal": "1", "pay_account_id": w["codes"]["1120"]}, headers=view)
    assert r.status_code == 403


async def _balances(client, headers, own):
    """Balances by code; codes come from the owner's list (project nominees see none)."""
    r = await client.get(f"{API}/accounts", headers=headers)
    assert r.status_code == 200, r.text
    codes = {a["id"]: a["code"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    return {codes[a["id"]]: float(a["current_balance"]) for a in r.json()}


async def test_project_nominee_balances_count_only_their_projects(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[w["India"]["project"]])
    # entries: Home 40, India 40, UAE 70 on food
    assert (await _balances(client, view, w["own"]))["5300"] == 40
    assert (await _balances(client, w["own"], w["own"]))["5300"] == 150


async def test_project_nominee_reads_full_amounts_in_their_projects(env, mails):
    client, _, _ = env
    w = await _project_world(client)
    india, codes = w["India"]["project"], w["codes"]
    body = {"project_id": india, "date": "2026-12-03", "currency": "INR", "status": "posted", "lines": [
        {"account_id": codes["5400"], "direction": "debit", "amount": "1234.56", "split_mode": "absolute", "split_primary": "600"},
        {"account_id": codes["1110"], "direction": "credit", "amount": "1234.56", "split_mode": "absolute", "split_primary": "600"}]}
    txn = await _created(await client.post(f"{API}/transactions", json=body, headers=w["own"]))
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[india])
    read = await client.get(f"{API}/transactions/{txn}", headers=view)
    assert read.status_code == 200, read.text
    assert {float(ln["amount"]) for ln in read.json()["lines"]} == {1234.56}
    assert {float(ln["shadow_amount"]) for ln in read.json()["lines"]} == {634.56}
    assert (await _balances(client, view, w["own"]))["5400"] == 1234.56


async def test_project_nominee_reads_documents_only_in_their_projects(env, mails, monkeypatch, tmp_path):
    from app.api.v1 import holdings as holdings_api

    monkeypatch.setattr(holdings_api.att.settings, "attachment_dir", str(tmp_path))
    client, _, _ = env
    w = await _project_world(client)
    pdf = b"%PDF-1.4\n%test\n"
    docs = {}
    for name in ("India", "UAE"):
        r = await client.post(f"{API}/holdings/{w[name]['holding']}/documents",
                              files={"file": (f"{name}.pdf", pdf, "application/pdf")}, headers=w["own"])
        assert r.status_code == 201, r.text
        docs[name] = r.json()["documents"][0]["id"]
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[w["India"]["project"]])
    got = await client.get(f"{API}/holdings/{w['India']['holding']}/documents/{docs['India']}", headers=view)
    assert got.status_code == 200 and got.content == pdf
    assert (await client.get(f"{API}/holdings/{w['UAE']['holding']}/documents/{docs['UAE']}", headers=view)).status_code == 404


async def test_deleted_projects_do_not_widen_access(env, mails):
    client, sysdb, _ = env
    w = await _project_world(client)
    india = w["India"]["project"]
    view = await _open_nominee(client, w["own"], w["nom"], w["nom_sub"], mails, all_projects=False, project_ids=[india])
    assert (await client.get(f"{API}/transactions", headers=view)).json() != []
    async with sysdb() as s:  # the owner deletes India, the nominee's only project
        await s.execute(text("UPDATE project SET deleted_at = now() WHERE id = :p"), {"p": india})
        await s.commit()
    assert (await client.get(f"{API}/projects", headers=view)).json() == []
    assert (await client.get(f"{API}/transactions", headers=view)).json() == []
    assert (await client.get(f"{API}/vaults", headers=view)).json() == []
    assert (await client.get(f"{API}/holdings", headers=view)).json() == []
    assert (await client.get(f"{API}/instruments", headers=view)).json() == []
    # asking again names no projects rather than a blank
    nominee_id = next(n["id"] for n in (await client.get(f"{API}/nominees", headers=w["own"])).json())
    assert (await client.post(f"{API}/nominees/{nominee_id}/refuse", headers=w["own"])).status_code == 200
    mails.clear()
    assert (await client.post(f"{API}/nominations/{nominee_id}/request", headers=w["nom"])).status_code == 200
    assert any("read-only access to no projects of" in b for _to, _s, b in mails), mails


async def test_changing_projects_tells_a_told_nominee_and_is_logged(env, mails):
    client, _, _ = env
    org, owner_sub, own, nom_sub, nom, *_ = await _world(client)
    ids = await _two_projects(client, own)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, all_projects=False, project_ids=[ids["India"]])
    email = f"{nom_sub}@example.com"
    before = len(mails)
    same = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": [ids["India"]]}, headers=own)
    assert same.status_code == 200 and len(mails) == before  # nothing changed, nothing sent
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": [ids["UAE"]]}, headers=own)
    assert r.status_code == 200
    told = [(s, b) for to, s, b in mails[before:] if to == email]
    assert len(told) == 1 and "changed" in told[0][0] and "UAE" in told[0][1] and "India" not in told[0][1]

    log = (await client.get(f"{API}/activity", headers=own)).json()
    actions = [row["action"] for row in log]
    assert "nominee.add" in actions and actions.count("nominee.projects") == 1
    row = next(x for x in log if x["action"] == "nominee.projects")
    assert row["details"] == {"email": email, "scope": "UAE"}
    # nominee changes are the owner's business: an admin's activity list leaves them out
    admin = auth(signed(f"adm-{uuid.uuid4().hex[:6]}", org_id=org, org_role="admin", permissions=OWNER))
    assert not any(x["action"].startswith("nominee.") for x in (await client.get(f"{API}/activity", headers=admin)).json())


async def test_changing_projects_of_an_untold_nominee_sends_nothing(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    ids = await _two_projects(client, own)
    email = f"{nom_sub}@example.com"
    r = await client.post(f"{API}/nominees", headers=own, json={
        "email": email, "inactivity_days": 30, "notify_now": False, "all_projects": False, "project_ids": [ids["India"]]})
    assert r.status_code == 201
    await client.patch(f"{API}/nominees/{r.json()['id']}", json={"all_projects": True}, headers=own)
    assert not any(to == email for to, _s, _b in mails)


async def test_archived_chosen_projects_stay_listed(env, mails):
    client, _, _ = env
    org, _, own, nom_sub, nom, *_ = await _world(client)
    ids = await _two_projects(client, own)
    nominee_id, _ = await _nominate(client, own, nom, nom_sub, mails, all_projects=False, project_ids=[ids["India"], ids["UAE"]])
    assert (await client.post(f"{API}/projects/{ids['UAE']}/archive", headers=own)).status_code == 200
    listed = next(n for n in (await client.get(f"{API}/nominees", headers=own)).json() if n["id"] == nominee_id)
    assert listed["projects"] == [{"id": ids["India"], "name": "India", "archived": False},
                                  {"id": ids["UAE"], "name": "UAE", "archived": True}]
    # and it can be unticked
    r = await client.patch(f"{API}/nominees/{nominee_id}", json={"all_projects": False, "project_ids": [ids["India"]]}, headers=own)
    assert [p["name"] for p in r.json()["projects"]] == ["India"]


async def test_project_list_has_a_limit(env, mails):
    client, _, _ = env
    org, _, own, *_ = await _world(client)
    many = [str(uuid.uuid4()) for _ in range(501)]
    r = await client.post(f"{API}/nominees", json={"email": "z@example.com", "all_projects": False, "project_ids": many}, headers=own)
    assert r.status_code == 422
