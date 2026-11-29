"""Transaction lifecycle: edit drafts, void with reason, correct, reverse, audit history."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

EDITOR_PERMS = ["transaction.create", "instrument.manage", "report.view", "transaction.view_shadow"]


async def _setup(client):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=EDITOR_PERMS))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    accounts = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    return own, ed, project, accounts


def _body(project, acc, amount="100", day="2026-03-01", status="posted", primary=None, desc="Lunch"):
    line = {"amount": amount}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
    return {
        "project_id": project,
        "date": day,
        "currency": "INR",
        "status": status,
        "description": desc,
        "lines": [
            {"account_id": acc["5300"]["id"], "direction": "debit", **line},
            {"account_id": acc["1110"]["id"], "direction": "credit", **line},
        ],
    }


async def _create(client, headers, body):
    r = await client.post(f"{API}/transactions", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _food(client, headers):
    accs = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=headers)).json()}
    return float(accs["5300"]["current_balance"])


async def _history(client, headers, txn_id):
    r = await client.get(f"{API}/transactions/{txn_id}/history", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_edit_draft_only(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    draft = await _create(client, own, _body(project, acc, status="draft"))
    patch = {
        "description": "Dinner",
        "lines": [
            {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "250"},
            {"account_id": acc["1110"]["id"], "direction": "credit", "amount": "250"},
        ],
    }
    r = await client.patch(f"{API}/transactions/{draft['id']}", json=patch, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["description"] == "Dinner"
    assert [float(ln["amount"]) for ln in r.json()["lines"]] == [250, 250]
    posted = await _create(client, own, _body(project, acc))
    r = await client.patch(f"{API}/transactions/{posted['id']}", json=patch, headers=own)
    assert r.status_code == 409, r.text


async def test_void_requires_reason_and_removes_from_balance(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    before = await _food(client, own)
    txn = await _create(client, own, _body(project, acc))
    assert await _food(client, own) == before + 100
    url = f"{API}/transactions/{txn['id']}/void"
    assert (await client.post(url, headers=own)).status_code == 422
    assert (await client.post(url, json={"reason": ""}, headers=own)).status_code == 422
    r = await client.post(url, json={"reason": "duplicate"}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "void" and r.json()["void_reason"] == "duplicate"
    assert await _food(client, own) == before
    assert (await client.post(url, json={"reason": "again"}, headers=own)).status_code == 409
    hist = await _history(client, own, txn["id"])
    assert [h["action"] for h in hist] == ["txn.create", "txn.void"]
    assert hist[-1]["details"]["reason"] == "duplicate"


async def test_correct_is_atomic(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    orig = await _create(client, own, _body(project, acc))
    url = f"{API}/transactions/{orig['id']}/correct"

    bad = _body(project, acc, amount="150")
    bad["lines"][1]["amount"] = "140"
    assert (await client.post(url, json=bad, headers=own)).status_code == 422
    got = (await client.get(f"{API}/transactions/{orig['id']}", headers=own)).json()
    assert got["status"] == "posted"

    r = await client.post(url, json=_body(project, acc, amount="150"), headers=own)
    assert r.status_code == 201, r.text
    new = r.json()
    assert new["replaces_id"] == orig["id"] and new["status"] == "posted"
    got = (await client.get(f"{API}/transactions/{orig['id']}", headers=own)).json()
    assert got["status"] == "void" and got["void_reason"] == "corrected"
    assert got["replaced_by_id"] == new["id"]
    all_txns = (await client.get(f"{API}/transactions", headers=own)).json()
    replacements = [
        t for t in all_txns if t["replaces_id"] == orig["id"] and t["status"] == "posted"
    ]
    assert len(replacements) == 1
    assert await _food(client, own) == 150


async def test_reverse_nets_to_zero(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    before = await _food(client, own)
    orig = await _create(client, own, _body(project, acc, primary="60"))
    r = await client.post(
        f"{API}/transactions/{orig['id']}/reverse", json={"date": None}, headers=own
    )
    assert r.status_code == 201, r.text
    rev = r.json()
    assert rev["reversal_of_id"] == orig["id"] and rev["status"] == "posted"
    assert rev["description"] == "Reversal of: Lunch"
    assert [ln["direction"] for ln in rev["lines"]] == ["credit", "debit"]
    assert [float(ln["shadow_amount"]) for ln in rev["lines"]] == [40, 40]
    assert await _food(client, own) == before
    got = (await client.get(f"{API}/transactions/{orig['id']}", headers=own)).json()
    assert got["status"] == "posted"


async def test_restricted_member_cannot_void_correct_edit_or_reverse_hidden_entry(env):
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": project, "access_level": "editor"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    hidden = await _create(client, own, _body(project, acc, amount="1000", primary="400"))
    draft = await _create(
        client, own, _body(project, acc, amount="1000", primary="400", status="draft")
    )
    base = f"{API}/transactions/{hidden['id']}"
    r = await client.post(f"{base}/void", json={"reason": "x"}, headers=ed)
    assert r.status_code == 403 and "amounts you" in r.json()["detail"]
    r = await client.post(f"{base}/correct", json=_body(project, acc), headers=ed)
    assert r.status_code == 403
    r = await client.patch(
        f"{API}/transactions/{draft['id']}", json={"description": "x"}, headers=ed
    )
    assert r.status_code == 403
    # Ruling R16: Reverse is refused too
    r = await client.post(f"{base}/reverse", json={}, headers=ed)
    assert r.status_code == 403 and r.json()["detail"] == "this entry has amounts you can't see"
    got = (await client.get(base, headers=own)).json()
    assert got["status"] == "posted" and got["reversed_by_id"] is None


async def test_shadow_visible_callers_can_reverse_hidden_entry(env):
    """R16 limits Reverse of split entries to callers who see shadow amounts on the project."""
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [
            {"project_id": project, "access_level": "editor", "can_view_shadow": True}
        ]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    for who in (own, ed):
        hidden = await _create(client, own, _body(project, acc, amount="1000", primary="400"))
        r = await client.post(f"{API}/transactions/{hidden['id']}/reverse", json={}, headers=who)
        assert r.status_code == 201, r.text
        assert [float(ln["amount"]) for ln in r.json()["lines"]] == [1000, 1000]
        assert [float(ln["shadow_amount"]) for ln in r.json()["lines"]] == [600, 600]


async def test_lock_scope(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    jan = await _create(client, own, _body(project, acc, day="2026-01-15"))
    feb = await _create(client, own, _body(project, acc, day="2026-02-10"))
    jan_draft = await _create(client, own, _body(project, acc, day="2026-01-10", status="draft"))
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": "2026-01-31"}, headers=own
    )
    assert r.status_code == 200, r.text

    r = await client.post(f"{API}/transactions/{jan['id']}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 409
    r = await client.post(
        f"{API}/transactions/{feb['id']}/correct",
        json=_body(project, acc, day="2026-01-20"),
        headers=own,
    )
    assert r.status_code == 409
    r = await client.post(
        f"{API}/transactions/{jan['id']}/reverse", json={"date": "2026-02-05"}, headers=own
    )
    assert r.status_code == 201, r.text
    r = await client.post(
        f"{API}/transactions/{jan['id']}/reverse", json={"date": "2026-01-20"}, headers=own
    )
    assert r.status_code == 409
    r = await client.patch(
        f"{API}/transactions/{jan_draft['id']}", json={"description": "x"}, headers=own
    )
    assert r.status_code == 409


async def test_audit_details_hide_shadow(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    split = _body(project, acc, amount="1234.5", primary="234.5")
    txn = await _create(client, own, {**split, "status": "draft"})
    r = await client.patch(
        f"{API}/transactions/{txn['id']}", json={"lines": split["lines"]}, headers=own
    )
    assert r.status_code == 200, r.text
    await client.post(f"{API}/transactions/{txn['id']}/post", headers=own)
    await client.post(f"{API}/transactions/{txn['id']}/void", json={"reason": "r"}, headers=own)
    hist = await _history(client, own, txn["id"])
    assert [h["action"] for h in hist] == ["txn.create", "txn.edit", "txn.post", "txn.void"]
    assert all(h["actor_sub"] == "own" for h in hist)
    blob = str(hist)
    assert "1234.5" not in blob and "shadow" not in blob and "1000" not in blob
    assert "234.5" in blob  # primary amounts are recorded


async def test_lock_date_change_is_audited(env):
    client, sys_sessions, _ = env
    own, _ed, _project, _acc = await _setup(client)
    r = await client.put(
        f"{API}/households/current/lock-date", json={"lock_date": "2026-01-31"}, headers=own
    )
    assert r.status_code == 200, r.text
    async with sys_sessions() as s:
        rows = (
            await s.execute(
                text("select details from audit_log where action = 'household.lock_date'")
            )
        ).all()
    assert any(d[0] == {"old": None, "new": "2026-01-31"} for d in rows), rows


async def test_reverse_allowed_onto_account_that_became_heading(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    before = await _food(client, own)
    orig = await _create(client, own, _body(project, acc))
    r = await client.post(
        f"{API}/accounts", json={"name": "Veg", "parent_account_id": acc["5300"]["id"]}, headers=own
    )
    assert r.status_code == 201, r.text
    assert await _food(client, own) == before + 100
    r = await client.post(f"{API}/transactions/{orig['id']}/reverse", json={}, headers=own)
    assert r.status_code == 201, r.text
    assert await _food(client, own) == before


async def test_correct_must_be_posted(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    orig = await _create(client, own, _body(project, acc))
    r = await client.post(
        f"{API}/transactions/{orig['id']}/correct",
        json=_body(project, acc, status="draft"),
        headers=own,
    )
    assert r.status_code == 422 and "always posted" in r.json()["detail"]
    got = (await client.get(f"{API}/transactions/{orig['id']}", headers=own)).json()
    assert got["status"] == "posted"


async def test_cannot_reverse_twice_but_can_reverse_a_reversal(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    orig = await _create(client, own, _body(project, acc))
    url = f"{API}/transactions/{orig['id']}/reverse"
    r = await client.post(url, json={}, headers=own)
    assert r.status_code == 201, r.text
    rev_id = r.json()["id"]
    r = await client.post(url, json={}, headers=own)
    assert r.status_code == 409 and "already been reversed" in r.json()["detail"]
    r = await client.post(f"{API}/transactions/{rev_id}/reverse", json={}, headers=own)
    assert r.status_code == 201, r.text


async def test_reversed_entry_cannot_be_voided_or_corrected(env):
    """Void/Correct of a reversed original would count the reversal alone (double effect)."""
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    before = await _food(client, own)
    orig = await _create(client, own, _body(project, acc))
    base = f"{API}/transactions/{orig['id']}"
    r = await client.post(f"{base}/reverse", json={}, headers=own)
    assert r.status_code == 201, r.text
    rev_id = r.json()["id"]
    got = (await client.get(base, headers=own)).json()
    assert got["reversed_by_id"] == rev_id
    assert (await client.get(f"{API}/transactions/{rev_id}", headers=own)).json()[
        "reversed_by_id"
    ] is None

    msg = "this entry was reversed; void the reversal first"
    r = await client.post(f"{base}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 409 and r.json()["detail"] == msg, r.text
    r = await client.post(f"{base}/correct", json=_body(project, acc, amount="70"), headers=own)
    assert r.status_code == 409 and r.json()["detail"] == msg, r.text
    assert await _food(client, own) == before

    # voiding the reversal un-reverses the original, which can then be voided
    r = await client.post(f"{API}/transactions/{rev_id}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.get(base, headers=own)).json()["reversed_by_id"] is None
    r = await client.post(f"{base}/void", json={"reason": "x"}, headers=own)
    assert r.status_code == 200, r.text
    assert await _food(client, own) == before


async def test_status_conflict_wins_over_hidden_amounts(env):
    """A wrong-status request is 409 whatever the caller can see (status is checked first)."""
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": project, "access_level": "editor"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    posted = await _create(client, own, _body(project, acc, amount="1000", primary="400"))
    void = await _create(client, own, _body(project, acc, amount="1000", primary="400"))
    r = await client.post(
        f"{API}/transactions/{void['id']}/void", json={"reason": "x"}, headers=own
    )
    assert r.status_code == 200, r.text

    r = await client.patch(
        f"{API}/transactions/{posted['id']}", json={"description": "x"}, headers=ed
    )
    assert r.status_code == 409 and "only drafts" in r.json()["detail"], r.text
    r = await client.post(
        f"{API}/transactions/{void['id']}/correct", json=_body(project, acc), headers=ed
    )
    assert r.status_code == 409 and "only posted" in r.json()["detail"], r.text
    r = await client.post(
        f"{API}/transactions/{void['id']}/void", json={"reason": "x"}, headers=ed
    )
    assert r.status_code == 409 and "already void" in r.json()["detail"], r.text


async def test_reversal_cannot_be_corrected(env):
    """Correcting a reversal would void it and unlink it from the original (double count)."""
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    before = await _food(client, own)
    orig = await _create(client, own, _body(project, acc))
    r = await client.post(f"{API}/transactions/{orig['id']}/reverse", json={}, headers=own)
    assert r.status_code == 201, r.text
    rev_id = r.json()["id"]
    r = await client.post(
        f"{API}/transactions/{rev_id}/correct", json=_body(project, acc, amount="70"), headers=own
    )
    assert r.status_code == 409 and r.json()["detail"] == "void the reversal and reverse again"
    rev = (await client.get(f"{API}/transactions/{rev_id}", headers=own)).json()
    assert rev["status"] == "posted"
    assert (await client.get(f"{API}/transactions/{orig['id']}", headers=own)).json()[
        "reversed_by_id"
    ] == rev_id
    assert await _food(client, own) == before
