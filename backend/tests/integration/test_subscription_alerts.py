"""Subscription alerts: the day before a subscription is charged, its creator and assignee are told."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.api.v1 import recurring as recurring_api
from app.core.config import settings
from app.models.household import HouseholdMember
from app.models.notification import Notification
from app.models.user import AppUser
from app.services import mailer, subscription_alerts, whatsapp
from app.services.notifications import run_notifications, send_due
from tests.integration.helpers import API, accounts_by_code, auth, set_org_currency, signed

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage", "budget.manage", "transaction.view_shadow"]
EVE = datetime(2027, 3, 9, 9, 0, tzinfo=UTC)  # the day before 10 Mar 2027, 09:00 UTC
CHARGE = "2027-03-10"


@pytest.fixture
def sent(monkeypatch):
    out = {"mail": [], "wa": []}

    async def deliver(to, subject, body, *, reply_to=None, from_name=None):
        out["mail"].append((to, subject, body, from_name))

    async def send_template(to, params, template=None):
        out["wa"].append((to, list(params), template))

    monkeypatch.setattr(mailer, "deliver", deliver)
    monkeypatch.setattr(whatsapp, "send_template", send_template)
    monkeypatch.setattr(recurring_api, "_today", lambda: date(2027, 3, 1))
    return out


class W:
    pass


async def _world(client) -> W:
    """An owner and a member editing project Home."""
    w = W()
    org = uuid.uuid4()
    tag = uuid.uuid4().hex[:6]
    w.subs = {"own": f"sown-{tag}", "mem": f"smem-{tag}"}
    w.h = {
        "own": auth(signed(w.subs["own"], org_id=org, org_role="owner", permissions=OWNER)),
        "mem": auth(signed(w.subs["mem"], org_id=org, org_role="member", permissions=["transaction.create", "report.view"])),
    }
    await set_org_currency(client, w.h["own"], "USD")
    w.home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=w.h["own"])).json()["id"]
    w.ids = {k: (await client.get(f"{API}/me", headers=hh)).json()["id"] for k, hh in w.h.items()}
    await _access(client, w, "editor")
    codes = await accounts_by_code(client, w.h["own"])
    w.expense, w.cash = codes["5300"], codes["1120"]
    return w


async def _access(client, w, level):
    r = await client.patch(f"{API}/members/{w.subs['mem']}/access", headers=w.h["own"],
                           json={"project_access": [{"project_id": w.home, "access_level": level}]})
    assert r.status_code == 200, r.text


async def _sub(client, w, name="Streaming", amount="15", **over) -> dict:
    body = {
        "name": name, "project_id": w.home, "currency": "USD", "mode": "post", "kind": "subscription",
        "frequency": "monthly", "interval": 1, "start_date": CHARGE,
        "lines": [{"account_id": w.expense["id"], "direction": "debit", "amount": amount},
                  {"account_id": w.cash["id"], "direction": "credit", "amount": amount}],
    } | over
    r = await client.post(f"{API}/recurring", json=body, headers=w.h["own"])
    assert r.status_code == 201, r.text
    return r.json()


def _to(sent, w, who):
    return [m for m in sent["mail"] if m[0] == f"{w.subs[who]}@example.com"]


async def _statuses(sys_sessions):
    async with sys_sessions() as s:
        # email and WhatsApp rows only; the bell's in-app rows have their own tests
        rows = (await s.execute(select(Notification).where(Notification.kind == subscription_alerts.KIND,
                                                           Notification.channel != "inapp"))).scalars()
        return sorted((str(r.user_id), r.channel, r.status) for r in rows)


async def test_creator_and_assignee_each_get_one_email_the_day_before(env, sent):
    client, _, _ = env
    w = await _world(client)
    await _sub(client, w, assignee_id=w.ids["mem"])
    await run_notifications(EVE - timedelta(minutes=1))
    assert sent["mail"] == []
    await run_notifications(EVE)
    assert len(_to(sent, w, "own")) == 1 and len(_to(sent, w, "mem")) == 1
    await run_notifications(EVE + timedelta(hours=3))
    assert len(sent["mail"]) == 2


async def test_creator_who_is_assignee_gets_one_alert(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    await _sub(client, w, assignee_id=w.ids["own"])
    await run_notifications(EVE)
    assert len(sent["mail"]) == 1
    assert await _statuses(sys_sessions) == [(w.ids["own"], "email", "sent")]


async def test_not_before_nine_local(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.id == uuid.UUID(w.ids["own"])).values(time_zone="Asia/Kolkata"))
        await s.commit()
    await _sub(client, w)
    nine_ist = datetime(2027, 3, 9, 3, 30, tzinfo=UTC)
    await run_notifications(nine_ist - timedelta(minutes=1))
    assert sent["mail"] == []
    await run_notifications(nine_ist)
    assert len(sent["mail"]) == 1


async def test_member_without_entry_permission_gets_none(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    await _sub(client, w, assignee_id=w.ids["mem"])
    assert await subscription_alerts.produce(EVE) == 4  # email + in-app each
    async with sys_sessions() as s:  # authYantra narrowed their permissions on their last visit
        await s.execute(update(HouseholdMember).where(HouseholdMember.user_id == uuid.UUID(w.ids["mem"]))
                        .values(token_permissions=["report.view"]))
        await s.commit()
    await send_due(EVE)
    assert _to(sent, w, "mem") == [] and len(_to(sent, w, "own")) == 1
    assert (w.ids["mem"], "email", "cancelled") in await _statuses(sys_sessions)
    # and a later run does not queue them again
    assert await subscription_alerts.produce(EVE + timedelta(hours=1)) == 0


async def test_lost_project_access_cancels(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    await _sub(client, w, assignee_id=w.ids["mem"])
    assert await subscription_alerts.produce(EVE) == 4  # email + in-app each
    await _access(client, w, "none")
    await send_due(EVE)
    assert _to(sent, w, "mem") == []
    assert (w.ids["mem"], "email", "cancelled") in await _statuses(sys_sessions)


async def test_skipping_moves_the_alert_to_the_new_date(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    rid = (await _sub(client, w))["id"]
    assert await subscription_alerts.produce(EVE) == 2  # email + in-app
    r = await client.post(f"{API}/recurring/{rid}/skip", headers=w.h["own"])
    assert r.status_code == 200 and r.json()["next_due"] == "2027-04-10"
    await send_due(EVE)
    assert sent["mail"] == []
    await run_notifications(datetime(2027, 4, 9, 9, 0, tzinfo=UTC))
    [(_to_addr, subject, _body, _from)] = sent["mail"]
    assert subject == "Subscription charged tomorrow: Streaming"
    async with sys_sessions() as s:
        rows = {(r.for_date.isoformat(), r.status) for r in (await s.execute(select(Notification).where(Notification.kind == subscription_alerts.KIND))).scalars()}
    assert rows == {("2027-03-10", "cancelled"), ("2027-04-10", "sent")}


async def test_inactive_or_non_subscription_gets_none(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    paused = (await _sub(client, w, name="Paused"))["id"]
    changed = (await _sub(client, w, name="Changed"))["id"]
    await _sub(client, w, name="Power", kind="bill")
    assert (await client.patch(f"{API}/recurring/{paused}", json={"active": False}, headers=w.h["own"])).status_code == 200
    assert await subscription_alerts.produce(EVE) == 2  # only "Changed": email + in-app
    assert (await client.patch(f"{API}/recurring/{changed}", json={"kind": "bill"}, headers=w.h["own"])).status_code == 200
    await send_due(EVE)
    assert sent["mail"] == []
    assert await _statuses(sys_sessions) == [(w.ids["own"], "email", "cancelled")]


async def test_switched_off_email_cancels(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    await _sub(client, w)
    assert await subscription_alerts.produce(EVE) == 2  # email + in-app
    r = await client.put(f"{API}/me/notifications", json={"subscription_alert_email": False}, headers=w.h["own"])
    assert r.status_code == 200, r.text
    await send_due(EVE)
    assert sent["mail"] == []
    assert await _statuses(sys_sessions) == [(w.ids["own"], "email", "cancelled")]


async def test_to_do_switch_does_not_stop_subscription_alerts(env, sent):
    client, _, _ = env
    w = await _world(client)
    await _sub(client, w)
    await client.put(f"{API}/me/notifications", json={"todo_alert_email": False}, headers=w.h["own"])
    await run_notifications(EVE)
    assert len(sent["mail"]) == 1


async def test_amount_line_left_out_when_not_fixed(env, sent):
    client, _, _ = env
    w = await _world(client)
    await _sub(client, w, mode="draft", lines=[{"account_id": w.expense["id"], "direction": "debit", "amount": None},
                                                {"account_id": w.cash["id"], "direction": "credit", "amount": None}])
    await run_notifications(EVE)
    [(_t, _s, body, _f)] = sent["mail"]
    assert "Amount:" not in body and "Charged on: 10 Mar 2027" in body


async def test_email_text(env, sent):
    client, _, _ = env
    w = await _world(client)
    await _sub(client, w, name="Music  plan\nfamily")
    await run_notifications(EVE)
    [(_t, subject, body, from_name)] = sent["mail"]
    base = settings.frontend_base_url
    assert subject == "Subscription charged tomorrow: Music plan family"
    assert from_name == "CountPanda"
    assert body.startswith(f"Hello {w.subs['own']},\n\nMusic plan family\nAmount: 15.00 USD\nCharged on: 10 Mar 2027\nProject: Home\n")
    assert f"\nSee your subscriptions: {base}/recurring\n" in body
    assert body.endswith(f"\n--\nAutomated message from countpanda.com\nChange these alerts in your Profile: {base}/profile")


async def test_email_never_names_an_account(env, sent):
    client, _, _ = env
    w = await _world(client)
    await _sub(client, w)
    await run_notifications(EVE)
    [(_t, subject, body, _f)] = sent["mail"]
    for account in (w.expense, w.cash):
        assert account["name"] not in subject and account["name"] not in body


async def test_charge_date_arrived_cancels(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    await _sub(client, w)
    assert await subscription_alerts.produce(EVE) == 2  # email + in-app
    await send_due(datetime(2027, 3, 10, 0, 30, tzinfo=UTC))
    assert sent["mail"] == []
    assert await _statuses(sys_sessions) == [(w.ids["own"], "email", "cancelled")]


async def test_whatsapp_when_agreed(env, sent, monkeypatch):
    client, sys_sessions, _ = env
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "whatsapp_token", "t")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "1")
    monkeypatch.setattr(settings, "whatsapp_templates", {"subscription_due": "subscription_due_v1"})
    w = await _world(client)
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.id == uuid.UUID(w.ids["own"]))
                        .values(whatsapp_number="+442079460958", whatsapp_opt_in_at=datetime.now(UTC)))
        await s.commit()
    await _sub(client, w)
    await run_notifications(EVE)
    assert sent["wa"] == [("+442079460958", [w.subs["own"], "Streaming", "15.00 USD", "10 Mar 2027", sent["wa"][0][1][4]],
                           "subscription_due_v1")]
    assert len(sent["mail"]) == 1


async def test_inapp_row_queued_with_email_and_switch(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    await _sub(client, w)
    await subscription_alerts.produce(EVE)
    async with sys_sessions() as s:
        rows = (await s.execute(select(Notification).where(Notification.kind == subscription_alerts.KIND))).scalars().all()
    assert sorted(r.channel for r in rows) == ["email", "inapp"]
    assert len({r.send_at for r in rows}) == 1


async def test_inapp_switch_off_no_inapp_row(env, sent):
    client, sys_sessions, _ = env
    w = await _world(client)
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.id == uuid.UUID(w.ids["own"])).values(subscription_alert_inapp=False))
        await s.commit()
    await _sub(client, w)
    await subscription_alerts.produce(EVE)
    async with sys_sessions() as s:
        rows = (await s.execute(select(Notification).where(Notification.kind == subscription_alerts.KIND))).scalars().all()
    assert [r.channel for r in rows] == ["email"]
