"""Statement layouts: an organisation teaches, edits, offers and picks them; the PDF preview checks totals."""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.models.statement_layout import StatementLayout
from tests.fixtures.make_statements import with_summary
from tests.integration.helpers import API, TEST_DB_URL, make_org
from tests.integration.test_statement_password import _card_book, _editor

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

FIX = Path(__file__).parent.parent / "fixtures"
TOTAL = {"total_due": {"label": "Total amount due", "where": "same_line", "index": 0}}
FULL = {
    **TOTAL,
    "previous_balance": {"label": "previous balance", "where": "below", "index": 0},
    "credits": {"label": "payments & credits", "where": "below", "index": 0},
    "charges": {"label": "purchases & charges", "where": "below", "index": 0},
    "minimum_due": {"label": "minimum amount due", "where": "same_line", "index": 0},
}


async def _create(client, h, anchors=TOTAL, name="Lotus card"):
    return await client.post(f"{API}/statement-layouts", json={"name": name, "bank": "Lotus", "anchors": anchors}, headers=h)


async def _preview(client, h, b, content: bytes, **extra):
    form = {"project_id": b["project"], "source_account_id": b["card"], "currency": "USD", "format": "pdf", **extra}
    return await client.post(f"{API}/transactions/import/preview", data=form,
                             files={"file": ("s.pdf", content, "application/pdf")}, headers=h)


async def test_create_list_edit_delete(env):
    client, _sys, _ = env
    own, _org, _b = await _card_book(client)
    r = await _create(client, own)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["status"] == "private" and made["own"] is True
    assert made["anchors"]["total_due"] == {"label": "total amount due", "where": "same_line", "index": 0}
    listed = (await client.get(f"{API}/statement-layouts", headers=own)).json()
    assert [l["id"] for l in listed] == [made["id"]]
    r = await client.patch(f"{API}/statement-layouts/{made['id']}", json={"name": "Lotus Platinum"}, headers=own)
    assert r.status_code == 200 and r.json()["name"] == "Lotus Platinum"
    assert (await client.delete(f"{API}/statement-layouts/{made['id']}", headers=own)).status_code == 204
    assert (await client.get(f"{API}/statement-layouts", headers=own)).json() == []


async def test_a_layout_needs_total_due_and_known_figures(env):
    client, _sys, _ = env
    own, _org, _b = await _card_book(client)
    no_total = {"minimum_due": {"label": "minimum due", "where": "same_line", "index": 0}}
    assert (await _create(client, own, no_total)).status_code == 422
    assert (await _create(client, own, {**TOTAL, "cashback": TOTAL["total_due"]})).status_code == 422
    numbers_only = {"total_due": {"label": "4315 0003 ₹", "where": "same_line", "index": 0}}
    assert (await _create(client, own, numbers_only)).status_code == 422


async def test_labels_are_stored_cleaned(env):
    client, sysdb, _ = env
    own, _org, _b = await _card_book(client)
    typed = {"total_due": {"label": "Total due for 4315XXXX0003 (₹)", "where": "same_line", "index": 0}}
    made = (await _create(client, own, typed)).json()
    async with sysdb() as s:
        stored = (await s.execute(text("SELECT anchors FROM statement_layout WHERE id = :i"), {"i": made["id"]})).scalar_one()
    assert stored == {"total_due": {"label": "total due for", "where": "same_line", "index": 0}}


async def test_offer_and_withdraw_offer_and_editing_withdraws_it(env):
    client, _sys, _ = env
    own, _org, _b = await _card_book(client)
    lid = (await _create(client, own)).json()["id"]
    r = await client.post(f"{API}/statement-layouts/{lid}/offer", headers=own)
    assert r.status_code == 200 and r.json()["status"] == "offered"
    assert (await client.post(f"{API}/statement-layouts/{lid}/offer", headers=own)).status_code == 409
    r = await client.post(f"{API}/statement-layouts/{lid}/withdraw-offer", headers=own)
    assert r.status_code == 200 and r.json()["status"] == "private"
    await client.post(f"{API}/statement-layouts/{lid}/offer", headers=own)
    r = await client.patch(f"{API}/statement-layouts/{lid}", json={"bank": "Lotus Bank"}, headers=own)
    assert r.json()["status"] == "private"


async def test_another_organisations_layout_is_not_found(env):
    client, _sys, _ = env
    own, _org, b = await _card_book(client)
    other, _ = await make_org(client)
    theirs = (await _create(client, other)).json()["id"]
    assert (await client.patch(f"{API}/statement-layouts/{theirs}", json={"name": "x"}, headers=own)).status_code == 404
    assert (await client.post(f"{API}/statement-layouts/{theirs}/offer", headers=own)).status_code == 404
    assert (await client.delete(f"{API}/statement-layouts/{theirs}", headers=own)).status_code == 404
    r = await client.put(f"{API}/accounts/{b['card']}/statement-layout", json={"layout_id": theirs}, headers=own)
    assert r.status_code == 404
    r = await _preview(client, own, b, with_summary(), layout_id=theirs)
    assert r.status_code == 404


async def test_only_account_managers_teach_and_set_card_layouts(env):
    client, sysdb, _ = env
    own, org, b = await _card_book(client)
    ed = await _editor(client, sysdb, org, b["project"])
    assert (await _create(client, ed)).status_code == 403
    lid = (await _create(client, own)).json()["id"]
    assert (await client.post(f"{API}/statement-layouts/{lid}/offer", headers=ed)).status_code == 403
    r = await client.put(f"{API}/accounts/{b['card']}/statement-layout", json={"layout_id": lid}, headers=ed)
    assert r.status_code == 403
    # an importer may still pick a layout for one preview
    r = await _preview(client, ed, b, with_summary(), layout_id=lid)
    assert r.status_code == 200 and r.json()["totals"]["figures"]["total_due"] == "4152.05"


async def test_the_preview_checks_totals_with_the_card_layout(env):
    client, _sys, _ = env
    own, _org, b = await _card_book(client)
    lid = (await _create(client, own, FULL)).json()["id"]
    r = await client.put(f"{API}/accounts/{b['card']}/statement-layout", json={"layout_id": lid}, headers=own)
    assert r.status_code == 200 and r.json()["statement_layout_id"] == lid
    body = (await _preview(client, own, b, with_summary())).json()
    totals = body["totals"]
    assert totals["layout_id"] == lid and totals["layout_name"] == "Lotus card" and totals["withdrawn"] is False
    assert totals["figures"] == {"total_due": "4152.05", "previous_balance": "15499.00", "credits": "15999.00",
                                 "charges": "4652.05", "minimum_due": "210.00"}
    assert [(c["name"], c["ok"]) for c in totals["checks"]] == [("charges", True), ("credits", True), ("balance", True)]
    assert body["suggested_layouts"] == []
    assert any("Total amount due" in l["text"] for l in body["other_lines"])
    assert all(l["pieces"] and {"x0", "x1", "text"} <= set(l["pieces"][0]) for l in body["other_lines"])


async def test_without_a_card_layout_the_preview_suggests_one(env):
    client, _sys, _ = env
    own, _org, b = await _card_book(client)
    lid = (await _create(client, own, FULL)).json()["id"]
    await _create(client, own, {"total_due": {"label": "amount payable", "where": "same_line", "index": 0}}, name="Other")
    body = (await _preview(client, own, b, with_summary())).json()
    assert body["totals"] is None
    assert [s["id"] for s in body["suggested_layouts"]] == [lid]


async def test_a_withdrawn_shared_layout_asks_for_another(env):
    client, sysdb, _ = env
    own, _org, b = await _card_book(client)
    gone = StatementLayout(id=uuid.uuid4(), household_id=None, name="Old shared", bank="", anchors=TOTAL, status="withdrawn")
    async with sysdb() as s:
        s.add(gone)
        await s.flush()
        await s.execute(text("UPDATE account SET statement_layout_id = :l WHERE id = :a"), {"l": gone.id, "a": b["card"]})
        await s.commit()
    r = await _preview(client, own, b, with_summary())
    assert r.status_code == 200 and len(r.json()["rows"]) == 7
    totals = r.json()["totals"]
    assert totals["withdrawn"] is True and totals["checks"] == [] and totals["layout_name"] is None


async def test_csv_previews_are_unchanged(env):
    client, _sys, _ = env
    own, _org, b = await _card_book(client)
    form = {"project_id": b["project"], "source_account_id": b["card"], "currency": "USD", "format": "csv",
            "date_column": "date", "payee_column": "payee", "amount_column": "amount"}
    r = await client.post(f"{API}/transactions/import/preview", data=form,
                          files={"file": ("s.csv", b"date,payee,amount\n2026-11-02,Shop,10.00\n", "text/csv")}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["totals"] is None and r.json()["other_lines"] == [] and r.json()["suggested_layouts"] == []


async def test_a_layout_checks_the_lines_already_read_without_the_file(env):
    """Final review I-2: choosing or teaching a layout needs no second upload (and no second password)."""
    client, _sys, _ = env
    own, _org, b = await _card_book(client)
    lid = (await _create(client, own, FULL)).json()["id"]
    body = (await _preview(client, own, b, with_summary())).json()
    sent = {"other_lines": body["other_lines"], "amounts": [r["amount"] for r in body["rows"]]}
    r = await client.post(f"{API}/statement-layouts/{lid}/check", json=sent, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["figures"]["total_due"] == "4152.05"
    assert [(c["name"], c["ok"]) for c in r.json()["checks"]] == [("charges", True), ("credits", True), ("balance", True)]
    other, _ = await make_org(client)
    theirs = (await _create(client, other)).json()["id"]
    assert (await client.post(f"{API}/statement-layouts/{theirs}/check", json=sent, headers=own)).status_code == 404
    too_many = {"other_lines": (body["other_lines"] * 201)[:201], "amounts": []}
    assert (await client.post(f"{API}/statement-layouts/{lid}/check", json=too_many, headers=own)).status_code == 422
