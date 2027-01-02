"""Zakat privacy: delete everything, account deletion, never in the family backup, and who gets 404."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.models.user import AppUser
from app.models.zakat import ZakatAudit, ZakatCard, ZakatSettings
from tests.integration import helpers
from tests.integration.helpers import API, book, make_org
from tests.integration.test_account_deletion import _token
from tests.integration.test_todos import (  # noqa: F401  (fixture)
    _acting,
    _open_nominee,
    _world,
    mails,
)
from tests.integration.test_webhook_receiver import _fire, wenv  # noqa: F401  (fixture)
from tests.integration.test_zakat_tables import _me

GOLD = {"metal": "gold", "weight_g": 20, "purity": "22K", "share_pct": 50}


async def _on(client, h, on=True):
    r = await client.put(f"{API}/me/optional-features", json={"zakat_manager": on}, headers=h)
    assert r.status_code == 200, r.text


async def _gold(client, h, project, name="Bangles"):
    r = await client.post(f"{API}/holdings", json={"name": name, "kind": "gold", "project_id": project, "currency": "INR"}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


async def _fill(client, h, project, gold=None):
    """Settings and a card for the person behind ``h``; returns the card id and the holding."""
    await _on(client, h)
    assert (await client.put(f"{API}/zakat/settings", json={"anniversary_month": 9, "anniversary_day": 1}, headers=h)).status_code == 200
    gold = gold or await _gold(client, h, project)
    r = await client.put(f"{API}/zakat/cards", json={"holding_id": gold, **GOLD}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["id"], gold


async def _counts(sys_sessions, uid) -> tuple[int, int, int]:
    async with sys_sessions() as s:
        return tuple([
            (await s.execute(select(func.count()).select_from(m).where(m.user_id == uid))).scalar_one()
            for m in (ZakatSettings, ZakatCard, ZakatAudit)
        ])


async def _delete_all(client, h, confirm="DELETE"):
    return await client.request("DELETE", f"{API}/zakat/data", json={"confirm": confirm}, headers=h)


# ---- delete all my Zakat data ----------------------------------------------------------------------------

async def test_delete_all_needs_confirmation(env):
    client, sys_sessions, _ = env
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    await _fill(client, h, b["project"])
    uid = await _me(client, h)
    before = await _counts(sys_sessions, uid)
    assert (await _delete_all(client, h, confirm="delete")).status_code == 422
    assert (await client.request("DELETE", f"{API}/zakat/data", json={}, headers=h)).status_code == 422
    assert await _counts(sys_sessions, uid) == before


async def test_delete_all_removes_everything_and_leaves_one_audit_row(env):
    client, sys_sessions, _ = env
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    await _fill(client, h, b["project"])
    uid = await _me(client, h)
    assert (await _delete_all(client, h)).status_code == 204
    assert await _counts(sys_sessions, uid) == (0, 0, 1)
    async with sys_sessions() as s:
        row = (await s.execute(select(ZakatAudit).where(ZakatAudit.user_id == uid))).scalar_one()
    assert (row.entity, row.action, row.before, row.after) == ("all", "delete_all", None, None)
    assert (await client.get(f"{API}/zakat/cards", headers=h)).json() == []


async def test_delete_all_works_when_switched_off(env):
    client, sys_sessions, _ = env
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    await _fill(client, h, b["project"])
    uid = await _me(client, h)
    await _on(client, h, False)
    assert (await _delete_all(client, h)).status_code == 204
    assert await _counts(sys_sessions, uid) == (0, 0, 1)


async def test_delete_all_keeps_other_peoples_records(env, mails):  # noqa: F811
    client, sys_sessions, _ = env
    w = await _world(client)
    _card, gold = await _fill(client, w.own, w.home)
    await _fill(client, w.ed, w.home, gold)
    ed = uuid.UUID(w.ids["ed"])
    before = await _counts(sys_sessions, ed)
    assert (await _delete_all(client, w.own)).status_code == 204
    assert await _counts(sys_sessions, ed) == before


# ---- account deletion and backups -----------------------------------------------------------------------

async def test_account_deletion_forgets_zakat(wenv):  # noqa: F811
    client, sysdb = wenv
    org = uuid.uuid4()
    h = _token("del-zakat", org)
    await helpers.set_org_currency(client, h, "INR")
    b = await book(client, h)
    await _fill(client, h, b["project"])
    assert (await _delete_all(client, h)).status_code == 204  # leaves only the "deleted everything" audit row
    await _fill(client, h, b["project"])
    async with sysdb() as s:
        uid = (await s.execute(select(AppUser.id).where(AppUser.auth_subject == "del-zakat"))).scalar_one()
    assert all(n > 0 for n in await _counts(sysdb, uid))
    assert (await _fire(client, "user.deleted", {"user_id": "del-zakat"})).status_code == 204
    assert await _counts(sysdb, uid) == (0, 0, 0)


@pytest.mark.parametrize("event", ["member.removed", "user.blocked"])
async def test_leaving_an_organization_removes_zakat_there(wenv, event):  # noqa: F811
    """A removed (or blocked) member can no longer reach "delete all" there, so their Zakat rows go with them."""
    client, sysdb = wenv
    org = uuid.uuid4()
    tag = uuid.uuid4().hex[:6]
    own = _token(f"own-{tag}", org)
    await helpers.set_org_currency(client, own, "INR")
    b = await book(client, own)
    _card, gold = await _fill(client, own, b["project"])
    mem = _token(f"mem-{tag}", org, role="editor", perms=["transaction.create", "report.view"])
    assert (await client.get(f"{API}/me", headers=mem)).status_code == 200
    await _on(client, mem)
    assert (await client.put(f"{API}/zakat/settings", json={"day_offset": 1}, headers=mem)).status_code == 200
    async with sysdb() as s:
        owner_id, member_id = [(await s.execute(select(AppUser.id).where(AppUser.auth_subject == sub))).scalar_one()
                               for sub in (f"own-{tag}", f"mem-{tag}")]
    owner_before = await _counts(sysdb, owner_id)
    assert (await _counts(sysdb, member_id))[0] == 1
    data = {"org_id": str(org), "user_id": f"mem-{tag}"} if event == "member.removed" else {"user_id": f"mem-{tag}"}
    assert (await _fire(client, event, data)).status_code == 204
    assert await _counts(sysdb, member_id) == (0, 0, 0)
    assert await _counts(sysdb, owner_id) == owner_before


async def test_forget_person_finds_audit_only_households(env):
    """After "delete all", only the audit row is left; account deletion still removes it."""
    from app.services.zakat.forget import forget_person

    client, sys_sessions, _ = env
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    await _fill(client, h, b["project"])
    uid = await _me(client, h)
    assert (await _delete_all(client, h)).status_code == 204
    assert await _counts(sys_sessions, uid) == (0, 0, 1)
    assert await forget_person(uid) == 1
    assert await _counts(sys_sessions, uid) == (0, 0, 0)


async def test_backup_never_contains_zakat(env):
    client, _, _ = env
    h, _org = await make_org(client, currency="INR")
    b = await book(client, h)
    await _fill(client, h, b["project"])
    backup = await client.get(f"{API}/export/data", headers=h)
    assert backup.status_code == 200, backup.text
    assert "zakat" not in backup.text.lower()
    assert '"purity"' not in backup.text and '"share_pct"' not in backup.text


# ---- the access matrix ----------------------------------------------------------------------------------

def _calls(gold: str, card_id: str) -> list[tuple[str, str, dict]]:
    return [
        ("GET", "/zakat/status", {}),
        ("GET", "/zakat/settings", {}),
        ("PUT", "/zakat/settings", {"json": {"day_offset": 1}}),
        ("GET", "/zakat/calendar", {"params": {"year": 1446}}),
        ("GET", "/zakat/cards", {}),
        ("GET", "/zakat/cards", {"params": {"holding_id": gold}}),
        ("PUT", "/zakat/cards", {"json": {"holding_id": gold, **GOLD}}),
        ("DELETE", f"/zakat/cards/{card_id}", {}),
        ("DELETE", "/zakat/data", {"json": {"confirm": "DELETE"}}),
    ]


async def _all_rows(sys_sessions) -> list:
    async with sys_sessions() as s:
        out = []
        for m in (ZakatSettings, ZakatCard, ZakatAudit):
            out += [(m.__tablename__, r.id, r.updated_at if hasattr(r, "updated_at") else None)
                    for r in (await s.execute(select(m))).scalars()]
        return sorted(out, key=str)


async def test_access_matrix(env, mails):  # noqa: F811
    client, sys_sessions, _ = env
    w = await _world(client)
    card_id, gold = await _fill(client, w.own, w.home)
    await _fill(client, w.ed, w.home, gold)
    await _on(client, w.out)
    nominee = await _open_nominee(client, w, mails)
    await _on(client, {k: v for k, v in nominee.items() if k != "X-Nominee-For"})
    before = await _all_rows(sys_sessions)

    async def refused(h, calls, expect=404):
        for method, path, kw in calls:
            r = await client.request(method, f"{API}{path}", headers=h, **kw)
            assert r.status_code == expect, (method, path, r.status_code, r.text)
            assert "Bangles" not in r.text

    everything = _calls(gold, card_id)
    # support acting as the organization: reads 404 here, writes stop earlier at the read-only guard (403)
    await refused(_acting(w.org), [c for c in everything if c[0] == "GET"])
    await refused(_acting(w.org), [c for c in everything if c[0] != "GET"], expect=403)
    await refused(nominee, everything)  # an open nominee reading the owner's organization
    # a member with the switch off (everything but "delete all", which works off too)
    await _on(client, w.ed, False)
    await refused(w.ed, everything[:-1])
    # another member, switch on, reaching for the owner's card and an asset they cannot see
    await refused(w.out, [c for c in everything if "holding_id" in str(c) or card_id in c[1]])
    assert await _all_rows(sys_sessions) == before
