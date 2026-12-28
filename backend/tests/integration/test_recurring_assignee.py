"""Subscriptions: "Assigned to", offered and accepted only for members who can see the subscription.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import json
import uuid
from datetime import date

import pytest

from app.api.v1 import recurring as recurring_api
from tests.integration.helpers import API, TEST_DB_URL, auth, book, make_org, set_org_currency, signed

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage",
         "vault.read", "vault.manage", "transaction.view_shadow", "budget.manage"]


class World:
    pass


async def _world(client, monkeypatch) -> World:
    """An owner; ed (member, can make entries, editor on the book); vi (viewer role: no entries, editor
    on the book); out (member, no access to the book)."""
    monkeypatch.setattr(recurring_api, "_today", lambda: date(2026, 12, 28))
    w = World()
    w.org = uuid.uuid4()
    tag = uuid.uuid4().hex[:6]
    w.subs = {k: f"{k}-{tag}" for k in ("own", "ed", "vi", "out")}
    w.own = auth(signed(w.subs["own"], org_id=w.org, org_role="owner", permissions=OWNER))
    w.ed = auth(signed(w.subs["ed"], org_id=w.org, org_role="member", permissions=["transaction.create", "report.view"]))
    w.vi = auth(signed(w.subs["vi"], org_id=w.org, org_role="viewer", permissions=["report.view"]))
    w.out = auth(signed(w.subs["out"], org_id=w.org, org_role="member", permissions=["transaction.create", "report.view"]))
    await set_org_currency(client, w.own, "USD")
    w.b = await book(client, w.own)
    w.ids = {}
    for k in ("own", "ed", "vi", "out"):
        me = await client.get(f"{API}/me", headers=getattr(w, k))
        assert me.status_code == 200, me.text
        w.ids[k] = me.json()["id"]
    for k in ("ed", "vi"):
        await _grant(client, w, k, w.b["project"], "editor")
    return w


async def _grant(client, w, who, project, level):
    r = await client.patch(f"{API}/members/{w.subs[who]}/access",
                           json={"project_access": [{"project_id": project, "access_level": level}]},
                           headers=w.own)
    assert r.status_code == 200, r.text


def _body(w, **over):
    return {
        "name": "Streaming", "project_id": w.b["project"], "currency": "USD", "mode": "post", "kind": "subscription",
        "frequency": "monthly", "interval": 1, "start_date": "2027-01-05",
        "lines": [
            {"account_id": w.b["expense"], "direction": "debit", "amount": "15"},
            {"account_id": w.b["cash"], "direction": "credit", "amount": "15"},
        ],
    } | over


async def _create(client, w, **over):
    return await client.post(f"{API}/recurring", json=_body(w, **over), headers=w.own)


async def test_subscription_keeps_an_assignee_who_can_see_it(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    r = await _create(client, w, assignee_id=w.ids["ed"])
    assert r.status_code == 201, r.text
    got = r.json()
    assert (got["assignee_id"], got["assignee_has_access"]) == (w.ids["ed"], True)
    assert got["assignee_name"] == w.subs["ed"]
    listed = next(x for x in (await client.get(f"{API}/recurring", headers=w.own)).json() if x["id"] == got["id"])
    assert listed["assignee_id"] == w.ids["ed"]


async def test_assignee_must_be_able_to_make_entries(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    r = await _create(client, w, assignee_id=w.ids["vi"])
    assert r.status_code == 422 and r.json()["detail"] == "choose someone who can see this subscription"
    people = (await client.get(f"{API}/recurring/people", params={"project_id": w.b["project"]}, headers=w.own)).json()
    assert w.ids["vi"] not in {p["user_id"] for p in people}


async def test_assignee_without_project_access_rejected(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    r = await _create(client, w, assignee_id=w.ids["out"])
    assert r.status_code == 422, r.text
    r = await _create(client, w, assignee_id=str(uuid.uuid4()))
    assert r.status_code == 422, r.text


async def test_assignee_ignored_for_other_kinds(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    r = await _create(client, w, kind="bill", assignee_id=w.ids["ed"])
    assert r.status_code == 201, r.text
    assert r.json()["assignee_id"] is None


async def test_assignee_cleared_when_kind_changes_even_if_sent(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    rid = (await _create(client, w, assignee_id=w.ids["ed"])).json()["id"]
    r = await client.patch(f"{API}/recurring/{rid}", json={"kind": "bill", "assignee_id": w.ids["ed"]}, headers=w.own)
    assert r.status_code == 200, r.text
    assert r.json()["assignee_id"] is None
    r = await client.patch(f"{API}/recurring/{rid}", json={"kind": "subscription"}, headers=w.own)
    assert r.json()["assignee_id"] is None


async def test_assignee_set_changed_and_removed_by_update(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    rid = (await _create(client, w)).json()["id"]
    r = await client.patch(f"{API}/recurring/{rid}", json={"assignee_id": w.ids["ed"]}, headers=w.own)
    assert r.json()["assignee_id"] == w.ids["ed"]
    r = await client.patch(f"{API}/recurring/{rid}", json={"name": "Music"}, headers=w.own)
    assert r.json()["assignee_id"] == w.ids["ed"]  # left alone when not sent
    assert (await client.patch(f"{API}/recurring/{rid}", json={"assignee_id": w.ids["vi"]}, headers=w.own)).status_code == 422
    r = await client.patch(f"{API}/recurring/{rid}", json={"assignee_id": None}, headers=w.own)
    assert r.json()["assignee_id"] is None


async def test_moving_to_a_project_the_assignee_cannot_open_is_refused(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    rid = (await _create(client, w, assignee_id=w.ids["ed"])).json()["id"]
    other = await book(client, w.own, name="Shop")
    r = await client.patch(f"{API}/recurring/{rid}", json={
        "project_id": other["project"],
        "lines": [{"account_id": other["expense"], "direction": "debit", "amount": "15"},
                  {"account_id": other["cash"], "direction": "credit", "amount": "15"}]}, headers=w.own)
    assert r.status_code == 422 and r.json()["detail"] == "choose someone who can see this subscription"


async def test_assignee_who_lost_access_shows_without_access(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    rid = (await _create(client, w, assignee_id=w.ids["ed"])).json()["id"]
    await _grant(client, w, "ed", w.b["project"], "none")
    got = next(x for x in (await client.get(f"{API}/recurring", headers=w.own)).json() if x["id"] == rid)
    assert (got["assignee_id"], got["assignee_has_access"]) == (w.ids["ed"], False)


async def test_people_lists_only_those_who_can_see(env, monkeypatch):
    client, _, _ = env
    w = await _world(client, monkeypatch)
    r = await client.get(f"{API}/recurring/people", params={"project_id": w.b["project"]}, headers=w.own)
    assert r.status_code == 200, r.text
    assert {p["user_id"] for p in r.json()} == {w.ids["own"], w.ids["ed"]}
    # someone who cannot open the project learns nothing about it
    r = await client.get(f"{API}/recurring/people", params={"project_id": w.b["project"]}, headers=w.out)
    assert r.status_code == 404


async def test_restore_empties_subscription_assignee(env, monkeypatch):
    client, sys_sessions, _ = env
    w = await _world(client, monkeypatch)
    name = f"Sub-{uuid.uuid4().hex[:6]}"
    assert (await _create(client, w, name=name, assignee_id=w.ids["ed"])).status_code == 201
    data = json.loads((await client.get(f"{API}/export/data", headers=w.own)).content)
    assert [r["assignee_id"] for r in data["tables"]["recurring_entry"] if r["name"] == name] == [w.ids["ed"]]
    o2, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 200, r.text
    got = [x for x in (await client.get(f"{API}/recurring", headers=o2)).json() if x["name"] == name]
    assert [x["assignee_id"] for x in got] == [None]
