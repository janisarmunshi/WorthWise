"""Role rights: editors create accounts, members only enter entries, auditors post journal entries (JVs)
that have no cash or bank line. Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

# authYantra's built-in catalog (scripts/seed_worthwise_role_catalog.py)
EDITOR = ["transaction.create", "account.manage", "instrument.manage", "report.view"]
MEMBER = ["transaction.create", "report.view"]
AUDITOR = ["transaction.journal", "report.view", "transaction.view_shadow"]


async def _world(client):
    org = uuid.uuid4()
    own = dev("own", org, "owner")
    await set_org_currency(client, auth(own))
    project = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=auth(own))).json()["id"]
    codes = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=auth(own))).json()}
    return org, own, project, codes


async def _join(client, own, org, sub, role, perms, project=None, level=None):
    token = signed(sub, org_id=org, org_role=role, permissions=perms)
    assert (await client.get(f"{API}/me", headers=auth(token))).status_code == 200
    if project and level:
        r = await client.patch(
            f"{API}/members/{sub}/access",
            json={"project_access": [{"project_id": project, "access_level": level}]},
            headers=auth(own),
        )
        assert r.status_code == 200, r.text
    return token


def _txn(project, debit, credit, amount="50"):
    return {
        "project_id": project,
        "date": date(2026, 11, 1).isoformat(),
        "currency": "INR",
        "status": "posted",
        "lines": [
            {"account_id": debit, "direction": "debit", "amount": amount},
            {"account_id": credit, "direction": "credit", "amount": amount},
        ],
    }


# --- accounts ------------------------------------------------------------------------------------

async def test_editor_creates_account(env):
    client, _, _ = env
    org, own, _p, codes = await _world(client)
    ed = await _join(client, own, org, "ed", "editor", EDITOR)
    r = await client.post(f"{API}/accounts", json={"name": "Fuel", "parent_account_id": codes["5000"]["id"]},
                          headers=auth(ed))
    assert r.status_code == 201, r.text


async def test_member_cannot_create_account(env):
    client, _, _ = env
    org, own, _p, codes = await _world(client)
    mem = await _join(client, own, org, "mem", "member", MEMBER)
    r = await client.post(f"{API}/accounts", json={"name": "Fuel", "parent_account_id": codes["5000"]["id"]},
                          headers=auth(mem))
    assert r.status_code == 403


async def test_member_enters_entries_with_existing_accounts(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    mem = await _join(client, own, org, "mem2", "member", MEMBER, project, "editor")
    r = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["1110"]["id"]),
                          headers=auth(mem))
    assert r.status_code == 201, r.text


# --- auditor journal entries ---------------------------------------------------------------------

async def test_auditor_posts_jv_with_view_only_access(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    aud = await _join(client, own, org, "aud", "auditor", AUDITOR, project, "viewer")
    r = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["2300"]["id"]),
                          headers=auth(aud))
    assert r.status_code == 201, r.text


async def test_auditor_refused_cash_line(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    aud = await _join(client, own, org, "aud2", "auditor", AUDITOR, project, "viewer")
    r = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["1110"]["id"]),
                          headers=auth(aud))
    assert r.status_code == 403
    assert "cash" in r.json()["detail"]


async def test_auditor_refused_card_line(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    assert codes["2100"]["is_cash"] is True
    card = (await client.post(
        f"{API}/accounts", json={"name": "Visa card", "parent_account_id": codes["2100"]["id"]}, headers=auth(own)
    )).json()
    aud = await _join(client, own, org, "aud5", "auditor", AUDITOR, project, "viewer")
    r = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], card["id"]),
                          headers=auth(aud))
    assert r.status_code == 403
    assert "card" in r.json()["detail"]


async def test_auditor_needs_access_to_the_project(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    aud = await _join(client, own, org, "aud3", "auditor", AUDITOR)
    r = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["2300"]["id"]),
                          headers=auth(aud))
    assert r.status_code == 403


async def test_auditor_cannot_void_an_entry_with_cash(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    aud = await _join(client, own, org, "aud4", "auditor", AUDITOR, project, "viewer")
    cash = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["1110"]["id"]),
                             headers=auth(own))
    assert cash.status_code == 201, cash.text
    r = await client.post(f"{API}/transactions/{cash.json()['id']}/void", json={"reason": "x"}, headers=auth(aud))
    assert r.status_code == 403


async def test_auditor_voids_a_jv(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    aud = await _join(client, own, org, "aud5", "auditor", AUDITOR, project, "viewer")
    jv = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["2300"]["id"]),
                           headers=auth(aud))
    r = await client.post(f"{API}/transactions/{jv.json()['id']}/void", json={"reason": "wrong"}, headers=auth(aud))
    assert r.status_code == 200, r.text


async def test_auditor_cannot_correct_a_jv_into_cash(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    aud = await _join(client, own, org, "aud6", "auditor", AUDITOR, project, "viewer")
    jv = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["2300"]["id"]),
                           headers=auth(aud))
    r = await client.post(f"{API}/transactions/{jv.json()['id']}/correct",
                          json=_txn(project, codes["5300"]["id"], codes["1110"]["id"]), headers=auth(aud))
    assert r.status_code == 403


async def test_viewer_still_cannot_post(env):
    client, _, _ = env
    org, own, project, codes = await _world(client)
    v = await _join(client, own, org, "vw", "viewer", ["report.view"], project, "viewer")
    r = await client.post(f"{API}/transactions", json=_txn(project, codes["5300"]["id"], codes["2300"]["id"]),
                          headers=auth(v))
    assert r.status_code == 403
