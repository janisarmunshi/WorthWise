"""Zakat settings and the Hijri calendar API: defaults, day 30 kept, checks, audit, one person's own."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models.zakat import ZakatAudit
from app.services.zakat import hijri
from tests.integration.helpers import API, auth, make_org, signed
from tests.integration.test_zakat_tables import _me

EDITOR = ["transaction.create", "report.view"]


async def _on(client, h):
    r = await client.put(f"{API}/me/optional-features", json={"zakat_manager": True}, headers=h)
    assert r.status_code == 200, r.text


async def _org_on(client):
    h, org = await make_org(client, currency="INR")
    await _on(client, h)
    return h, org


async def test_defaults_before_first_save(env):
    client, _, _ = env
    h, _org = await _org_on(client)
    r = await client.get(f"{API}/zakat/settings", headers=h)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["rule_set"] is None
    assert s["calendar"] == "umm_al_qura" and s["day_offset"] == 0
    assert s["anniversary_month"] is None and s["anniversary_day"] is None and s["anniversary"] is None
    assert s["currency"] == "INR"
    today = hijri.to_hijri(datetime.now(UTC).date(), "umm_al_qura")
    assert s["today_hijri"] == hijri.format_hijri(today)


async def test_save_and_read_back(env):
    client, _, _ = env
    h, _org = await _org_on(client)
    body = {"rule_set": "hanafi", "calendar": "tabular", "day_offset": 1,
            "anniversary_month": 9, "anniversary_day": 1, "currency": "aed"}
    r = await client.put(f"{API}/zakat/settings", json=body, headers=h)
    assert r.status_code == 200, r.text
    got = (await client.get(f"{API}/zakat/settings", headers=h)).json()
    assert {k: got[k] for k in body} == body | {"currency": "AED"}
    ann = got["anniversary"]
    occ = hijri.next_occurrence(9, 1, datetime.now(UTC).date(), "tabular", 1)
    assert ann["gregorian"] == occ.gregorian.isoformat()
    assert ann["hijri"] == hijri.format_hijri(occ.hijri)
    assert ann["shortened"] is False

    # a partial save changes only what was sent
    r = await client.put(f"{API}/zakat/settings", json={"day_offset": -1}, headers=h)
    assert r.json()["day_offset"] == -1 and r.json()["rule_set"] == "hanafi"


async def test_settings_keep_day_30(env):
    client, _, _ = env
    h, _org = await _org_on(client)
    today = datetime.now(UTC).date()
    month = next(m for m in range(1, 13) if hijri.next_occurrence(m, 30, today, "umm_al_qura").shortened)
    r = await client.put(f"{API}/zakat/settings", json={"anniversary_month": month, "anniversary_day": 30}, headers=h)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["anniversary_day"] == 30
    assert got["anniversary"]["shortened"] is True
    assert got["anniversary"]["hijri"].startswith("29 ")


@pytest.mark.parametrize("body", [
    {"calendar": "gregorian"},
    {"day_offset": 3},
    {"anniversary_month": 13, "anniversary_day": 1},
    {"anniversary_month": 5},
    {"rule_set": "jafari"},
    {"currency": "ZZZ"},
])
async def test_invalid_values_rejected(env, body):
    client, _, _ = env
    h, _org = await _org_on(client)
    assert (await client.put(f"{API}/zakat/settings", json=body, headers=h)).status_code == 422


async def test_settings_changes_are_audited(env):
    client, sys_sessions, _ = env
    h, _org = await _org_on(client)
    uid = await _me(client, h)
    await client.put(f"{API}/zakat/settings", json={"rule_set": "shafii"}, headers=h)
    await client.put(f"{API}/zakat/settings", json={"rule_set": "maliki"}, headers=h)
    async with sys_sessions() as s:
        rows = (await s.execute(select(ZakatAudit).where(ZakatAudit.user_id == uid).order_by(ZakatAudit.at))).scalars().all()
    assert [r.entity for r in rows] == ["settings", "settings"]
    assert [r.action for r in rows] == ["create", "update"]
    assert rows[0].before is None and rows[0].after["rule_set"] == "shafii"
    assert rows[1].before["rule_set"] == "shafii" and rows[1].after["rule_set"] == "maliki"


async def test_settings_are_per_person(env):
    client, _, _ = env
    own, org = await _org_on(client)
    member = auth(signed(f"mem-{uuid.uuid4().hex[:6]}", org_id=org, org_role="editor", permissions=EDITOR))
    assert (await client.get(f"{API}/me", headers=member)).status_code == 200
    await _on(client, member)
    await client.put(f"{API}/zakat/settings", json={"anniversary_month": 9, "anniversary_day": 27}, headers=own)
    await client.put(f"{API}/zakat/settings", json={"anniversary_month": 12, "anniversary_day": 10}, headers=member)
    mine = (await client.get(f"{API}/zakat/settings", headers=own)).json()
    theirs = (await client.get(f"{API}/zakat/settings", headers=member)).json()
    assert (mine["anniversary_month"], mine["anniversary_day"]) == (9, 27)
    assert (theirs["anniversary_month"], theirs["anniversary_day"]) == (12, 10)


async def test_calendar_month_lengths(env):
    client, _, _ = env
    h, _org = await _org_on(client)
    r = await client.get(f"{API}/zakat/calendar", params={"year": 1446, "calendar": "umm_al_qura", "offset": 0}, headers=h)
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["year"] == 1446
    assert c["month_lengths"] == [hijri.month_length(1446, m, "umm_al_qura") for m in range(1, 13)]
    assert c["month_names"] == list(hijri.MONTH_NAMES)
    assert (await client.get(f"{API}/zakat/calendar", params={"year": 1446, "calendar": "lunar"}, headers=h)).status_code == 422


async def test_settings_need_the_switch(env):
    client, _, _ = env
    h, _org = await make_org(client, currency="INR")
    assert (await client.get(f"{API}/zakat/settings", headers=h)).status_code == 404
    assert (await client.put(f"{API}/zakat/settings", json={"day_offset": 1}, headers=h)).status_code == 404
    assert (await client.get(f"{API}/zakat/calendar", params={"year": 1446}, headers=h)).status_code == 404
