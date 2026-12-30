"""Members who can't see an entry's hidden amounts can't reach them another way: not by exporting
the data, not through the entry's receipt, and not by entering a split themselves.

Uses the world from test_hidden_at_rest_figures: ``rm`` is an admin without the shadow right,
E1 (project A) is split, E4 (project A) is plain.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import text

from app.core.config import settings
from tests.integration.helpers import API, TEST_DB_URL, without_ids
from tests.integration.test_hidden_at_rest_figures import _line, _world

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
LOCKED = "locked entries"


@pytest.fixture(autouse=True)
def _dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "attachment_dir", str(tmp_path))
    return tmp_path


def _refused(r) -> bool:
    return r.status_code == 403 and r.json()["detail"] == LOCKED


async def test_export_needs_full_amounts_everywhere(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    for path in ("/export/transactions.csv", "/export/data"):
        r = await client.get(f"{API}{path}", headers=w["rm"])
        assert r.status_code == 403, (path, r.text)
        assert "100" not in without_ids(r.text)
        assert (await client.get(f"{API}{path}", headers=w["own"])).status_code == 200


async def _upload(client, headers, txn_id):
    return await client.post(
        f"{API}/transactions/{txn_id}/attachment",
        files={"file": ("r.pdf", PDF, "application/pdf")}, headers=headers,
    )


async def test_receipt_of_a_locked_entry_stays_out_of_reach(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own, rm = w["own"], w["rm"]
    split, plain = w["e1"]["id"], w["e4"]["id"]
    for txn_id in (split, plain):
        assert (await _upload(client, own, txn_id)).status_code == 200
    url = f"{API}/transactions/{split}/attachment"

    assert _refused(await client.get(url, headers=rm))
    assert _refused(await _upload(client, rm, split))
    assert _refused(await client.delete(url, headers=rm))

    g = await client.get(url, headers=own)
    assert g.status_code == 200 and g.content == PDF
    g = await client.get(f"{API}/transactions/{plain}/attachment", headers=rm)
    assert g.status_code == 200 and g.content == PDF


def _split_body(w, status="posted"):
    return {"project_id": w["a"], "date": "2026-03-10", "currency": "INR", "status": status,
            "lines": [_line(w["bank"], "debit", "100", "70"),
                      _line(w["income"], "credit", "100", "70")]}


def _plain_body(w, status="posted"):
    return {"project_id": w["a"], "date": "2026-03-10", "currency": "INR", "status": status,
            "lines": [_line(w["expense"], "debit", "10"), _line(w["bank"], "credit", "10")]}


async def test_restricted_member_cannot_enter_a_split(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    rm = w["rm"]
    for status in ("posted", "draft"):
        r = await client.post(f"{API}/transactions", json=_split_body(w, status), headers=rm)
        assert _refused(r), r.text
    r = await client.post(f"{API}/transactions", json=_plain_body(w, "draft"), headers=rm)
    assert r.status_code == 201, r.text
    draft = r.json()["id"]
    r = await client.patch(f"{API}/transactions/{draft}",
                           json={"lines": _split_body(w)["lines"]}, headers=rm)
    assert _refused(r), r.text
    r = await client.post(f"{API}/transactions/{w['e4']['id']}/correct",
                          json=_split_body(w), headers=rm)
    assert _refused(r), r.text
    # the plain entry was not voided by the refused correction
    read = await client.get(f"{API}/transactions/{w['e4']['id']}", headers=w["own"])
    assert read.json()["status"] == "posted"


async def test_owner_still_enters_a_split(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    r = await client.post(f"{API}/transactions", json=_split_body(w), headers=w["own"])
    assert r.status_code == 201, r.text


async def test_an_owner_sees_everything_despite_an_old_project_setting(env):
    """An owner who was once an admin may still have a per-project "no hidden sight" row."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access "
            "(id, member_id, project_id, access_level, can_view_shadow) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'viewer', false "
            "FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = 'own'"
        ), {"p": w["a"]})
        await s.commit()
    own = w["own"]
    assert (await client.get(f"{API}/export/transactions.csv", headers=own)).status_code == 200
    read = (await client.get(f"{API}/transactions/{w['e1']['id']}", headers=own)).json()
    assert {ln["shadow_amount"] for ln in read["lines"]} == {"30.0000"}


async def test_a_receipt_stays_behind_when_a_split_is_corrected_into_a_plain_entry(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own, rm = w["own"], w["rm"]
    split = w["e1"]["id"]
    assert (await _upload(client, own, split)).status_code == 200
    r = await client.post(f"{API}/transactions/{split}/correct", json=_plain_body(w), headers=own)
    assert r.status_code == 201, r.text
    plain = r.json()
    assert plain["attachment_name"] is None
    r = await client.get(f"{API}/transactions/{plain['id']}/attachment", headers=rm)
    assert r.status_code == 404
    # the receipt is still on the voided original, out of the restricted member's reach
    assert _refused(await client.get(f"{API}/transactions/{split}/attachment", headers=rm))
    g = await client.get(f"{API}/transactions/{split}/attachment", headers=own)
    assert g.status_code == 200 and g.content == PDF


async def test_a_receipt_follows_a_correction_that_stays_split_or_stays_plain(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own = w["own"]
    for txn_id, body in ((w["e1"]["id"], _split_body(w)), (w["e4"]["id"], _plain_body(w))):
        assert (await _upload(client, own, txn_id)).status_code == 200
        r = await client.post(f"{API}/transactions/{txn_id}/correct", json=body, headers=own)
        assert r.status_code == 201, r.text
        assert r.json()["attachment_name"] == "r.pdf"


def _rule(w, amount="25"):
    return {"name": "Rent", "project_id": w["a"], "currency": "INR", "mode": "draft",
            "frequency": "monthly", "interval": 1, "start_date": "2030-01-01",
            "lines": [{"account_id": w["expense"], "direction": "debit", "amount": amount},
                      {"account_id": w["bank"], "direction": "credit", "amount": amount}]}


async def test_recurring_amounts_are_plain_like_the_entries_they_make(env):
    """A rule can't hold a split, so its entries are plain; its amounts are shown to everyone."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own, rm = w["own"], w["rm"]
    r = await client.post(f"{API}/recurring", json=_rule(w), headers=own)
    assert r.status_code == 201, r.text
    rule = r.json()
    listed = (await client.get(f"{API}/recurring", headers=rm)).json()
    read = next(x for x in listed if x["id"] == rule["id"])
    assert [Decimal(ln["amount"]) for ln in read["lines"]] == [Decimal(25), Decimal(25)]
    r = await client.patch(f"{API}/recurring/{rule['id']}",
                           json={"lines": _rule(w, "30")["lines"]}, headers=rm)
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/recurring", json=_rule(w, "40"), headers=rm)
    assert r.status_code == 201, r.text
