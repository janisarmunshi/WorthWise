"""R22: ``member_project_access`` is enforced on projects and transactions.

Owners/admins (and acting-as product admins) see every project. Anyone else sees only projects
granted to them (access level above ``none``) and may write transactions only where they are
``editor`` or ``manager``. Shadow amounts stay redacted until the owner grants shadow visibility.
Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

# authYantra's editor permissions plus shadow visibility, so the per-member flag is what decides.
EDITOR_PERMS = ["transaction.create", "instrument.manage", "report.view", "transaction.view_shadow"]


async def _setup(client):
    org = uuid.uuid4()
    own = dev("own", org, "owner")
    ed = signed("ed", org_id=org, org_role="editor", permissions=EDITOR_PERMS)
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=auth(own))).json()["id"]
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=auth(own))).json()["id"]
    accounts = (await client.get(f"{API}/accounts", headers=auth(own))).json()
    assert len(accounts) >= 2
    acct1, acct2 = accounts[0]["id"], accounts[1]["id"]
    # The editor's first request creates their (grant-less) membership row.
    assert (await client.get(f"{API}/me", headers=auth(ed))).status_code == 200
    return own, ed, a, b, acct1, acct2


def _txn(project_id, acct1, acct2, *, status="draft"):
    return {
        "project_id": project_id,
        "date": date(2026, 10, 1).isoformat(),
        "currency": "INR",
        "status": status,
        "lines": [
            {
                "account_id": acct1,
                "direction": "debit",
                "amount": "100",
                "split_mode": "percent",
                "split_percent": "60",
            },
            {
                "account_id": acct2,
                "direction": "credit",
                "amount": "100",
                "split_mode": "percent",
                "split_percent": "60",
            },
        ],
    }


async def _grant(client, own, sub, project_id, level, **extra):
    r = await client.patch(
        f"{API}/members/{sub}/access",
        json={"project_access": [{"project_id": project_id, "access_level": level}], **extra},
        headers=auth(own),
    )
    assert r.status_code == 200, r.text


async def _names(client, token):
    r = await client.get(f"{API}/projects", headers=auth(token))
    assert r.status_code == 200, r.text
    return [p["name"] for p in r.json()]


async def test_editor_without_grants_sees_no_projects(env):
    client, _, _ = env
    _own, ed, *_ = await _setup(client)
    assert await _names(client, ed) == []


async def test_viewer_grant_shows_only_that_project(env):
    client, _, _ = env
    own, ed, a, _b, *_ = await _setup(client)
    assert await _names(client, ed) == []  # first sign-in creates the member row
    await _grant(client, own, "ed", a, "viewer")
    assert await _names(client, ed) == ["A"]


async def test_owner_sees_everything(env):
    client, _, _ = env
    own, _ed, a, b, acct1, acct2 = await _setup(client)
    assert await _names(client, own) == ["A", "B"]
    for p in (a, b):
        r = await client.post(f"{API}/transactions", json=_txn(p, acct1, acct2), headers=auth(own))
        assert r.status_code == 201, r.text
    r = await client.get(f"{API}/transactions", headers=auth(own))
    assert {t["project_id"] for t in r.json()} == {a, b}


async def test_editor_needs_editor_grant_to_write(env):
    client, _, _ = env
    own, ed, a, _b, acct1, acct2 = await _setup(client)
    assert await _names(client, ed) == []

    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(ed))
    assert r.status_code == 403
    assert r.json()["detail"] == "no write access to this project"

    await _grant(client, own, "ed", a, "viewer")
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(ed))
    assert r.status_code == 403

    # A txn the owner drafted in A: the viewer can read it but not post or void it.
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(own))
    txn_id = r.json()["id"]
    assert (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).status_code == 200
    for action in ("post", "void"):
        r = await client.post(f"{API}/transactions/{txn_id}/{action}", headers=auth(ed))
        assert r.status_code == 403, action

    await _grant(client, own, "ed", a, "editor")
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(ed))
    assert r.status_code == 201, r.text
    r = await client.post(f"{API}/transactions/{txn_id}/post", headers=auth(ed))
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/transactions/{txn_id}/void", headers=auth(ed))
    assert r.status_code == 200, r.text


async def test_editor_cannot_see_transactions_in_ungranted_project(env):
    client, _, _ = env
    own, ed, a, b, acct1, acct2 = await _setup(client)
    ta = (await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(own)))
    tb = (await client.post(f"{API}/transactions", json=_txn(b, acct1, acct2), headers=auth(own)))
    ta_id, tb_id = ta.json()["id"], tb.json()["id"]
    await _grant(client, own, "ed", a, "viewer")

    assert (await client.get(f"{API}/transactions/{tb_id}", headers=auth(ed))).status_code == 404
    assert (await client.get(f"{API}/transactions/{ta_id}", headers=auth(ed))).status_code == 200

    r = await client.get(f"{API}/transactions", headers=auth(ed))
    assert [t["id"] for t in r.json()] == [ta_id]
    r = await client.get(f"{API}/transactions", params={"project_id": b}, headers=auth(ed))
    assert r.status_code == 200 and r.json() == []

    # post/void on an invisible txn: 404, not a hint that it exists
    r = await client.post(f"{API}/transactions/{tb_id}/void", headers=auth(ed))
    assert r.status_code == 404


async def test_shadow_redacted_until_granted(env):
    client, _, _ = env
    own, ed, a, _b, acct1, acct2 = await _setup(client)
    r = await client.post(f"{API}/transactions", json=_txn(a, acct1, acct2), headers=auth(own))
    txn_id = r.json()["id"]
    await _grant(client, own, "ed", a, "viewer")

    lines = (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).json()["lines"]
    assert all(ln["restricted"] and ln["shadow_amount"] is None for ln in lines)
    assert {ln["amount"] for ln in lines} == {"60.0000"}

    r = await client.patch(
        f"{API}/members/ed/access", json={"can_view_shadow": True}, headers=auth(own)
    )
    assert r.status_code == 200, r.text
    lines = (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).json()["lines"]
    assert not any(ln["restricted"] for ln in lines)
    assert {ln["shadow_amount"] for ln in lines} == {"40.0000"}

    # A per-project override beats the member-wide flag.
    await _grant(client, own, "ed", a, "viewer")  # no override: still visible
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": a, "access_level": "viewer",
                                  "can_view_shadow": False}]},
        headers=auth(own),
    )
    assert r.status_code == 200
    lines = (await client.get(f"{API}/transactions/{txn_id}", headers=auth(ed))).json()["lines"]
    assert all(ln["restricted"] for ln in lines)
