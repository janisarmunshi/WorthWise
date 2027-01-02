"""Private Zakat cards: one person's own details on a holding, account or Money lent record."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models.zakat import ZakatAudit, ZakatCard
from tests.integration.helpers import API, auth, book, make_org, signed
from tests.integration.test_zakat_tables import _me

EDITOR = ["transaction.create", "report.view"]


async def _on(client, h):
    r = await client.put(f"{API}/me/optional-features", json={"zakat_manager": True}, headers=h)
    assert r.status_code == 200, r.text


async def _holding(client, h, project, kind="gold", name="Wedding gold set"):
    r = await client.post(f"{API}/holdings", json={"name": name, "kind": kind, "project_id": project, "currency": "INR"}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


async def _family(client):
    """Owner and a member (editor on the project), both with Zakat Manager on, and a gold holding."""
    own, org = await make_org(client, currency="INR")
    b = await book(client, own)
    sub = f"mem-{uuid.uuid4().hex[:6]}"
    mem = auth(signed(sub, org_id=org, org_role="editor", permissions=EDITOR))
    assert (await client.get(f"{API}/me", headers=mem)).status_code == 200
    r = await client.patch(f"{API}/members/{sub}/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "editor"}]}, headers=own)
    assert r.status_code == 200, r.text
    await _on(client, own)
    await _on(client, mem)
    gold = await _holding(client, own, b["project"])
    return own, mem, sub, b, gold


GOLD_CARD = {"metal": "gold", "usage": "personal", "form": "jewellery", "share_pct": 50,
             "weight_g": 50, "purity": "22K", "weight_allowance_pct": 2}


async def test_card_round_trip_for_gold(env):
    client, _, _ = env
    own, _mem, _sub, _b, gold = await _family(client)
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD}, headers=own)
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["target"] == {"type": "holding", "id": gold, "name": "Wedding gold set"}
    assert Decimal(c["purity_fraction"]) == Decimal("0.9167")
    assert Decimal(c["share_pct"]) == 50 and Decimal(c["weight_g"]) == 50 and Decimal(c["weight_allowance_pct"]) == 2
    assert c["purity"] == "22K" and c["form"] == "jewellery" and c["confirmed_at"] is not None
    got = (await client.get(f"{API}/zakat/cards", params={"holding_id": gold}, headers=own)).json()
    assert got["id"] == c["id"]
    listed = (await client.get(f"{API}/zakat/cards", headers=own)).json()
    assert [x["id"] for x in listed] == [c["id"]]
    # a second save updates the same card
    again = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD, "share_pct": 100}, headers=own)
    assert again.json()["id"] == c["id"] and Decimal(again.json()["share_pct"]) == 100


async def test_purity_rules(env):
    client, _, _ = env
    own, _mem, _sub, b, gold = await _family(client)
    silver = await _holding(client, own, b["project"], kind="other", name="Silver tray")
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": silver, "metal": "silver", "form": "utensil", "weight_g": 400}, headers=own)
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["purity_fraction"]) == Decimal("0.9")
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, "metal": "gold", "weight_g": 10, "purity": "other"}, headers=own)
    assert r.status_code == 422  # "other" needs the fraction
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, "metal": "gold", "weight_g": 10, "purity": "other", "purity_fraction": 0.585}, headers=own)
    assert r.status_code == 200 and Decimal(r.json()["purity_fraction"]) == Decimal("0.585")
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, "metal": "gold", "purity": "other", "purity_fraction": 1.2}, headers=own)
    assert r.status_code == 422
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, "metal": "silver"}, headers=own)
    assert r.status_code == 422  # a gold holding is gold


async def test_two_people_own_cards_on_same_gold(env):
    client, _, _ = env
    own, mem, _sub, _b, gold = await _family(client)
    a = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD, "share_pct": 60}, headers=own)
    m = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD, "share_pct": 40}, headers=mem)
    assert a.status_code == 200 and m.status_code == 200, (a.text, m.text)
    assert a.json()["id"] != m.json()["id"]
    mine = (await client.get(f"{API}/zakat/cards", params={"holding_id": gold}, headers=own)).json()
    theirs = (await client.get(f"{API}/zakat/cards", params={"holding_id": gold}, headers=mem)).json()
    assert Decimal(mine["share_pct"]) == 60 and Decimal(theirs["share_pct"]) == 40


async def test_owner_never_sees_a_members_card(env):
    client, _, _ = env
    own, mem, _sub, _b, gold = await _family(client)
    m = (await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD, "note": "my mother's"}, headers=mem)).json()
    assert (await client.get(f"{API}/zakat/cards", headers=own)).json() == []
    assert (await client.get(f"{API}/zakat/cards", params={"holding_id": gold}, headers=own)).json() is None
    assert (await client.delete(f"{API}/zakat/cards/{m['id']}", headers=own)).status_code == 404
    # the member's card is untouched
    assert (await client.get(f"{API}/zakat/cards", params={"holding_id": gold}, headers=mem)).json()["note"] == "my mother's"


async def test_card_hidden_when_project_access_is_removed(env):
    client, _, _ = env
    own, mem, sub, b, gold = await _family(client)
    assert (await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD}, headers=mem)).status_code == 200
    r = await client.patch(f"{API}/members/{sub}/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "none"}]}, headers=own)
    assert r.status_code == 200, r.text
    listed = await client.get(f"{API}/zakat/cards", headers=mem)
    assert listed.status_code == 200 and listed.json() == []
    assert "Wedding gold set" not in listed.text
    one = await client.get(f"{API}/zakat/cards", params={"holding_id": gold}, headers=mem)
    assert one.status_code == 404 and "Wedding gold set" not in one.text
    put = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD}, headers=mem)
    assert put.status_code == 404 and "Wedding gold set" not in put.text


async def test_metal_fields_only_for_metal_holdings(env):
    client, _, _ = env
    own, _mem, _sub, b, _gold = await _family(client)
    stock = await _holding(client, own, b["project"], kind="stock", name="Shares")
    assert (await client.put(f"{API}/zakat/cards", json={"holding_id": stock, "weight_g": 5}, headers=own)).status_code == 422
    assert (await client.put(f"{API}/zakat/cards", json={"holding_id": stock, "metal": "gold"}, headers=own)).status_code == 422
    assert (await client.put(f"{API}/zakat/cards", json={"holding_id": stock, "usage": "investment", "share_pct": 100}, headers=own)).status_code == 200


@pytest.mark.parametrize("body", [
    {},
    {"share_pct": 101},
    {"usage": "hobby"},
    {"detail": "castle"},
])
async def test_card_checks(env, body):
    client, _, _ = env
    own, _mem, _sub, b, gold = await _family(client)
    target = {} if body == {} else {"holding_id": gold}
    assert (await client.put(f"{API}/zakat/cards", json={**target, **body}, headers=own)).status_code == 422
    both = {"holding_id": gold, "account_id": b["cash"]}
    assert (await client.put(f"{API}/zakat/cards", json=both, headers=own)).status_code == 422


async def test_account_and_lending_cards(env):
    client, _, _ = env
    own, _mem, _sub, b, _gold = await _family(client)
    r = await client.put(f"{API}/zakat/cards", json={"account_id": b["cash"], "share_pct": 100}, headers=own)
    assert r.status_code == 200, r.text
    assert r.json()["target"]["type"] == "account"
    # a spending category is not something you own
    r = await client.put(f"{API}/zakat/cards", json={"account_id": b["expense"]}, headers=own)
    assert r.status_code == 422
    assert (await client.put(f"{API}/zakat/cards", json={"lending_id": str(uuid.uuid4())}, headers=own)).status_code == 404


async def test_deleting_the_holding_removes_cards(env):
    client, sys_sessions, _ = env
    own, mem, _sub, _b, gold = await _family(client)
    await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD}, headers=own)
    await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD}, headers=mem)
    r = await client.delete(f"{API}/holdings/{gold}", headers=own)
    assert r.status_code in (200, 204), r.text
    async with sys_sessions() as s:
        left = (await s.execute(select(ZakatCard).where(ZakatCard.holding_id == uuid.UUID(gold)))).scalars().all()
    assert left == []


async def test_card_changes_are_audited(env):
    client, sys_sessions, _ = env
    own, _mem, _sub, _b, gold = await _family(client)
    uid = await _me(client, own)
    c = (await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD}, headers=own)).json()
    await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD_CARD, "share_pct": 75}, headers=own)
    assert (await client.delete(f"{API}/zakat/cards/{c['id']}", headers=own)).status_code == 204
    async with sys_sessions() as s:
        rows = (await s.execute(select(ZakatAudit).where(ZakatAudit.user_id == uid, ZakatAudit.entity == "card")
                                .order_by(ZakatAudit.at))).scalars().all()
    assert [r.action for r in rows] == ["create", "update", "delete"]
    assert rows[0].before is None and rows[0].after["share_pct"] == "50.00"
    assert rows[1].before["share_pct"] == "50.00" and rows[1].after["share_pct"] == "75.00"
    assert rows[2].before["share_pct"] == "75.00" and rows[2].after is None
    assert (await client.get(f"{API}/zakat/cards", headers=own)).json() == []


async def test_cards_need_the_switch(env):
    client, _, _ = env
    own, _mem, _sub, _b, gold = await _family(client)
    await client.put(f"{API}/me/optional-features", json={"zakat_manager": False}, headers=own)
    assert (await client.get(f"{API}/zakat/cards", headers=own)).status_code == 404
    assert (await client.put(f"{API}/zakat/cards", json={"holding_id": gold}, headers=own)).status_code == 404
