"""The platform admin reviews offered statement layouts: share with everyone, decline with a note, edit, withdraw."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.fixtures.make_statements import with_summary
from tests.integration.helpers import API, TEST_DB_URL, auth, make_org, signed
from tests.integration.test_statement_layouts_api import FULL, TOTAL, _create, _preview
from tests.integration.test_statement_password import _card_book

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

ADMIN = auth(signed("platform-admin", org_id=uuid.uuid4(), org_role="owner", permissions=["account.manage"], product_admin=True))


async def _offered(client, h, anchors=TOTAL):
    lid = (await _create(client, h, anchors)).json()["id"]
    assert (await client.post(f"{API}/statement-layouts/{lid}/offer", headers=h)).status_code == 200
    return lid


async def test_only_the_platform_admin_reviews(env):
    client, _sys, _ = env
    own, _org, _b = await _card_book(client)
    lid = await _offered(client, own)
    assert (await client.get(f"{API}/admin/statement-layouts", headers=own)).status_code == 403
    for action in ("share", "decline", "withdraw"):
        r = await client.post(f"{API}/admin/statement-layouts/{lid}/{action}", json={"note": "x"}, headers=own)
        assert r.status_code == 403
    assert (await client.patch(f"{API}/admin/statement-layouts/{lid}", json={"name": "x"}, headers=own)).status_code == 403


async def test_the_admin_sees_offered_layouts_only(env):
    client, _sys, _ = env
    own, _org, _b = await _card_book(client)
    offered = await _offered(client, own)
    await _create(client, own, name="kept private")
    rows = (await client.get(f"{API}/admin/statement-layouts?status=offered", headers=ADMIN)).json()
    assert [r["id"] for r in rows] == [offered]
    assert rows[0]["org_name"] and rows[0]["anchors"]["total_due"]["label"] == "total amount due"


async def test_sharing_makes_a_copy_every_organisation_can_pick(env):
    client, sysdb, _ = env
    own, _org, _b = await _card_book(client)
    lid = await _offered(client, own, FULL)
    r = await client.post(f"{API}/admin/statement-layouts/{lid}/share", headers=ADMIN)
    assert r.status_code == 200, r.text
    shared_id = r.json()["id"]
    assert shared_id != lid and r.json()["status"] == "shared"
    mine = {l["id"]: l for l in (await client.get(f"{API}/statement-layouts", headers=own)).json()}
    assert mine[lid]["status"] == "private" and mine[shared_id]["own"] is False
    other, _o2, b2 = await _card_book(client)
    theirs = (await client.get(f"{API}/statement-layouts", headers=other)).json()
    assert [l["id"] for l in theirs] == [shared_id]
    body = (await _preview(client, other, b2, with_summary())).json()
    assert [s["id"] for s in body["suggested_layouts"]] == [shared_id]
    async with sysdb() as s:
        actions = (await s.execute(text("SELECT action FROM audit_log WHERE action LIKE 'layout.%'"))).scalars().all()
    assert actions == ["layout.share"]


async def test_a_declined_note_reaches_the_owner(env):
    client, _sys, _ = env
    own, _org, _b = await _card_book(client)
    lid = await _offered(client, own)
    r = await client.post(f"{API}/admin/statement-layouts/{lid}/decline", json={"note": "Label is a card number"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["status"] == "declined"
    mine = (await client.get(f"{API}/statement-layouts", headers=own)).json()
    assert mine[0]["status"] == "declined" and mine[0]["admin_note"] == "Label is a card number"
    assert (await client.post(f"{API}/admin/statement-layouts/{lid}/share", headers=ADMIN)).status_code == 409


async def test_editing_and_withdrawing_a_shared_layout(env):
    client, _sys, _ = env
    own, _org, b = await _card_book(client)
    lid = await _offered(client, own, FULL)
    shared_id = (await client.post(f"{API}/admin/statement-layouts/{lid}/share", headers=ADMIN)).json()["id"]
    r = await client.patch(f"{API}/admin/statement-layouts/{shared_id}", json={"name": "Lotus (all cards)", "bank": "Lotus"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["name"] == "Lotus (all cards)"
    assert (await client.patch(f"{API}/admin/statement-layouts/{lid}", json={"name": "x"}, headers=ADMIN)).status_code == 409
    assert (await client.put(f"{API}/accounts/{b['card']}/statement-layout", json={"layout_id": shared_id}, headers=own)).status_code == 200
    assert (await client.post(f"{API}/admin/statement-layouts/{shared_id}/withdraw", headers=ADMIN)).status_code == 200
    assert shared_id not in [l["id"] for l in (await client.get(f"{API}/statement-layouts", headers=own)).json()]
    totals = (await _preview(client, own, b, with_summary())).json()["totals"]
    assert totals["withdrawn"] is True
    other, _ = await make_org(client)
    assert (await client.get(f"{API}/statement-layouts", headers=other)).json() == []
