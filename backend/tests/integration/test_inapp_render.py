"""The bell's text for in-app alerts: made at read time, in the reader's own session, hidden once the alert
no longer applies to them (done, paid, moved on, or out of their sight)."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.notification import Notification
from app.services import subscription_alerts, todo_alerts
from app.services.nominees import scoped_session
from app.services.notifications import InAppItem, run_notifications
from tests.integration import test_subscription_alerts as subs_t
from tests.integration import test_todo_alerts as todo_t
from tests.integration.helpers import API
from tests.integration.test_subscription_alerts import sent  # noqa: F401 - fixture (also fixes "today")

EVE = todo_t.EVE


async def _inapp_row(sys_sessions, kind, user_id) -> Notification:
    async with sys_sessions() as s:
        return (await s.execute(select(Notification).where(
            Notification.kind == kind, Notification.channel == "inapp",
            Notification.user_id == uuid.UUID(user_id)))).scalar_one()


async def _render(module, row, now):
    s = await scoped_session(row.household_id, row.user_id)
    try:
        return await module.render_inapp(s, row, now)
    finally:
        await s.close()


async def test_todo_item_text(env, sent):  # noqa: F811
    client, sys_sessions, _ = env
    _subs, h, ids, _home, fam = await todo_t._world(client)
    await todo_t._add(client, h["own"], "Pay rent", fam)
    await run_notifications(EVE)
    row = await _inapp_row(sys_sessions, todo_alerts.KIND, ids["own"])
    assert row.status == "sent"
    item = await _render(todo_alerts, row, EVE)
    assert item == InAppItem(title="To-do due 10 Mar 2027", body="Pay rent · Family (Home)", link_path="/todos")


async def test_todo_done_hides_item(env, sent):  # noqa: F811
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await todo_t._world(client)
    todo = await todo_t._add(client, h["own"], "Pay rent")
    await run_notifications(EVE)
    r = await client.patch(f"{API}/todos/{todo['id']}", json={"done": True}, headers=h["own"])
    assert r.status_code == 200, r.text
    row = await _inapp_row(sys_sessions, todo_alerts.KIND, ids["own"])
    assert await _render(todo_alerts, row, EVE) is None


async def test_todo_out_of_sight_hides_item(env, sent):  # noqa: F811
    client, _sys, _ = env
    subs, h, ids, home, fam = await todo_t._world(client)
    await todo_t._add(client, h["mem"], "Water the plants", fam)
    await run_notifications(EVE)
    r = await client.patch(f"{API}/members/{subs['mem']}/access", headers=h["own"],
                           json={"project_access": [{"project_id": home, "access_level": "none"}]})
    assert r.status_code == 200, r.text
    row = await _inapp_row(_sys, todo_alerts.KIND, ids["mem"])
    assert await _render(todo_alerts, row, EVE) is None


async def test_item_survives_due_date(env, sent):  # noqa: F811
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await todo_t._world(client)
    await todo_t._add(client, h["own"], "Pay rent")
    await run_notifications(EVE)
    row = await _inapp_row(sys_sessions, todo_alerts.KIND, ids["own"])
    assert await _render(todo_alerts, row, EVE + timedelta(days=3)) is not None


async def test_subscription_item_text(env, sent):  # noqa: F811
    client, sys_sessions, _ = env
    w = await subs_t._world(client)
    await subs_t._sub(client, w)
    await run_notifications(EVE)
    row = await _inapp_row(sys_sessions, subscription_alerts.KIND, w.ids["own"])
    item = await _render(subscription_alerts, row, EVE)
    assert item == InAppItem(title="Streaming due 10 Mar 2027", body="15.00 USD", link_path="/recurring")


async def test_subscription_paid_hides_item(env, sent):  # noqa: F811
    client, sys_sessions, _ = env
    w = await subs_t._world(client)
    rid = (await subs_t._sub(client, w))["id"]
    await run_notifications(EVE)
    r = await client.post(f"{API}/recurring/{rid}/skip", headers=w.h["own"])
    assert r.status_code == 200, r.text
    row = await _inapp_row(sys_sessions, subscription_alerts.KIND, w.ids["own"])
    assert await _render(subscription_alerts, row, EVE) is None


async def test_subscription_project_access_removed_hides_item(env, sent):  # noqa: F811
    client, sys_sessions, _ = env
    w = await subs_t._world(client)
    await subs_t._sub(client, w, assignee_id=w.ids["mem"])
    await run_notifications(EVE)
    await subs_t._access(client, w, "none")
    row = await _inapp_row(sys_sessions, subscription_alerts.KIND, w.ids["mem"])
    assert await _render(subscription_alerts, row, EVE) is None


async def test_kinds_registered_with_render(env):
    from app.services import notification_kinds  # noqa: F401
    from app.services.notifications import KINDS

    assert KINDS[todo_alerts.KIND].render_inapp is todo_alerts.render_inapp
    assert KINDS[subscription_alerts.KIND].render_inapp is subscription_alerts.render_inapp
    assert KINDS["debt_reminder"].render_inapp is None if "debt_reminder" in KINDS else True
    _ = datetime.now(UTC)
