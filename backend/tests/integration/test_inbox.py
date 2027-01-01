"""The bell's inbox: each person's in-app alerts (current organisation) and CountPanda's announcements.

Nominees and support never reach it; promotions never count towards the badge and can be switched off;
alerts age out after 30 days, announcements through their show window (or 90 days without one)."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from app.api.v1 import inbox as inbox_api
from app.models.announcement import Announcement
from app.services.notifications import run_notifications
from tests.integration import test_todo_alerts as todo_t
from tests.integration import test_todos as todos_t
from tests.integration.helpers import API, auth, set_org_currency, signed
from tests.integration.test_todo_alerts import sent  # noqa: F401 - fixture
from tests.integration.test_todos import mails  # noqa: F401 - fixture

EVE = todo_t.EVE
NOW = EVE + timedelta(hours=1)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr(inbox_api, "_now", lambda: state["now"])
    return state


async def _inbox(client, h, **params):
    r = await client.get(f"{API}/me/inbox", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _count(client, h) -> int:
    r = await client.get(f"{API}/me/inbox/count", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["unread"]


async def _announce(sys_sessions, **over) -> str:
    data = dict(id=uuid.uuid4(), kind="service", title="Planned maintenance", body="Down 22:00-23:00 IST.",
                show_from=NOW - timedelta(hours=2), show_until=NOW + timedelta(days=1),
                published_at=NOW - timedelta(hours=2))
    data.update(over)
    async with sys_sessions() as s:
        s.add(Announcement(**data))
        await s.commit()
    return str(data["id"])


async def _alerts_world(client):
    subs, h, ids, home, fam = await todo_t._world(client)
    await todo_t._add(client, h["own"], "Pay rent")
    await todo_t._add(client, h["mem"], "Water the plants", fam)
    await run_notifications(EVE)
    return subs, h, ids


async def test_member_sees_only_own_alerts(env, sent, clock):  # noqa: F811
    client, _sys, _ = env
    _subs, h, _ids = await _alerts_world(client)
    own = [i for i in (await _inbox(client, h["own"]))["items"] if i["source"] == "alert"]
    mem = [i for i in (await _inbox(client, h["mem"]))["items"] if i["source"] == "alert"]
    assert len(own) == 1 and len(mem) == 1
    assert own[0]["id"] != mem[0]["id"]
    assert mem[0]["title"] == "To-do due 10 Mar 2027" and mem[0]["link_url"] == "/todos"
    assert mem[0]["link_label"] == "Open" and mem[0]["read"] is False and mem[0]["pinned"] is False
    assert await _count(client, h["own"]) == 1


async def test_nominee_and_acting_get_403(env, mails, clock):  # noqa: F811
    client, _sys, _ = env
    w = await todos_t._world(client)
    nominee = await todos_t._open_nominee(client, w, mails)
    acting = todos_t._acting(w.org)
    for h in (nominee, acting):
        assert (await client.get(f"{API}/me/inbox", headers=h)).status_code == 403
        assert (await client.get(f"{API}/me/inbox/count", headers=h)).status_code == 403
        assert (await client.post(f"{API}/me/inbox/read", json={"all": True}, headers=h)).status_code == 403
        assert (await client.post(f"{API}/me/inbox/promo-off", headers=h)).status_code == 403


async def test_other_household_alerts_hidden_announcement_read_everywhere(env, sent, clock):  # noqa: F811
    client, sys_sessions, _ = env
    subs, h, _ids = await _alerts_world(client)
    other_org = uuid.uuid4()
    there = auth(signed(subs["own"], org_id=other_org, org_role="owner", permissions=todo_t.OWNER))
    await set_org_currency(client, there)
    ann = await _announce(sys_sessions)
    assert [i["source"] for i in (await _inbox(client, there))["items"]] == ["announcement"]
    r = await client.post(f"{API}/me/inbox/read", json={"items": [{"source": "announcement", "id": ann}]}, headers=h["own"])
    assert r.status_code == 204, r.text
    (item,) = (await _inbox(client, there))["items"]
    assert item["read"] is True


async def test_promo_hidden_when_off_and_never_counted(env, clock):
    client, sys_sessions, _ = env
    h, _org = await _plain(client)
    await _announce(sys_sessions)
    await _announce(sys_sessions, kind="promo", title="New: guides", body="Read the loan guide.",
                    link_url="https://countpanda.com/india/loan-emi-tracker/", link_label="Read")
    assert await _count(client, h) == 1
    assert sorted(i["kind"] for i in (await _inbox(client, h))["items"]) == ["promo", "service"]
    assert (await client.post(f"{API}/me/inbox/promo-off", headers=h)).status_code == 204
    assert [i["kind"] for i in (await _inbox(client, h))["items"]] == ["service"]
    assert await _count(client, h) == 1


async def test_outside_window_hidden(env, clock):
    client, sys_sessions, _ = env
    h, _org = await _plain(client)
    await _announce(sys_sessions, title="Future", show_from=NOW + timedelta(hours=1))
    await _announce(sys_sessions, title="Past", show_from=NOW - timedelta(days=2), show_until=NOW - timedelta(days=1))
    await _announce(sys_sessions, title="Old", show_from=NOW - timedelta(days=91), show_until=None)
    await _announce(sys_sessions, title="Recent", show_from=NOW - timedelta(days=89), show_until=None)
    assert [i["title"] for i in (await _inbox(client, h))["items"]] == ["Recent"]


async def test_alert_older_than_30_days_hidden(env, sent, clock):  # noqa: F811
    client, _sys, _ = env
    _subs, h, _ids = await _alerts_world(client)
    clock["now"] = EVE + timedelta(days=29)
    assert len((await _inbox(client, h["own"]))["items"]) == 1
    clock["now"] = EVE + timedelta(days=31)
    assert (await _inbox(client, h["own"]))["items"] == []
    assert await _count(client, h["own"]) == 0


async def test_withdrawn_hidden(env, clock):
    client, sys_sessions, _ = env
    h, _org = await _plain(client)
    await _announce(sys_sessions, withdrawn_at=NOW - timedelta(minutes=5))
    assert (await _inbox(client, h))["items"] == []
    assert await _count(client, h) == 0


async def test_pinned_service_first(env, sent, clock):  # noqa: F811
    client, sys_sessions, _ = env
    _subs, h, _ids = await _alerts_world(client)
    await _announce(sys_sessions, kind="promo", title="Newest offer", show_from=NOW - timedelta(minutes=1))
    await _announce(sys_sessions, title="Maintenance", show_from=NOW - timedelta(days=3))
    items = (await _inbox(client, h["own"]))["items"]
    assert items[0]["title"] == "Maintenance" and items[0]["pinned"] is True
    assert items[1]["title"] == "Newest offer"


async def test_mark_read_and_all(env, sent, clock):  # noqa: F811
    client, sys_sessions, _ = env
    _subs, h, _ids = await _alerts_world(client)
    await _announce(sys_sessions)
    assert await _count(client, h["own"]) == 2
    alert = next(i for i in (await _inbox(client, h["own"]))["items"] if i["source"] == "alert")
    r = await client.post(f"{API}/me/inbox/read", json={"items": [{"source": "alert", "id": alert["id"]}]}, headers=h["own"])
    assert r.status_code == 204
    assert await _count(client, h["own"]) == 1
    assert (await client.post(f"{API}/me/inbox/read", json={"all": True}, headers=h["own"])).status_code == 204
    assert await _count(client, h["own"]) == 0
    assert all(i["read"] for i in (await _inbox(client, h["own"]))["items"])
    assert await _count(client, h["mem"]) == 2  # someone else's reads are their own


async def test_mark_read_ignores_other_peoples_and_unknown_ids(env, sent, clock):  # noqa: F811
    client, _sys, _ = env
    _subs, h, _ids = await _alerts_world(client)
    theirs = next(i for i in (await _inbox(client, h["mem"]))["items"] if i["source"] == "alert")
    r = await client.post(f"{API}/me/inbox/read", headers=h["own"], json={"items": [
        {"source": "alert", "id": theirs["id"]}, {"source": "announcement", "id": str(uuid.uuid4())}]})
    assert r.status_code == 204
    assert await _count(client, h["mem"]) == 1


async def test_paging_cursor(env, clock):
    client, sys_sessions, _ = env
    h, _org = await _plain(client)
    for n in range(35):
        await _announce(sys_sessions, kind="promo", title=f"Offer {n}", show_from=NOW - timedelta(minutes=n + 1))
    first = await _inbox(client, h)
    assert len(first["items"]) == 30 and first["next"]
    second = await _inbox(client, h, before=first["next"])
    assert len(second["items"]) == 5 and second["next"] is None
    titles = [i["title"] for i in first["items"] + second["items"]]
    assert titles == [f"Offer {n}" for n in range(35)]


async def test_bad_cursor_and_limit(env, clock):
    client, _sys, _ = env
    h, _org = await _plain(client)
    assert (await client.get(f"{API}/me/inbox", headers=h, params={"before": "!!!"})).status_code == 422
    assert (await client.get(f"{API}/me/inbox", headers=h, params={"limit": 51})).status_code == 422


async def _plain(client):
    org = uuid.uuid4()
    h = auth(signed(f"plain-{uuid.uuid4().hex[:6]}", org_id=org, org_role="owner", permissions=todo_t.OWNER))
    await set_org_currency(client, h)
    return h, org

