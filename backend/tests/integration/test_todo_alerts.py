"""To-do alerts: the day before a to-do's date, its creator and its assignee are told, by email and WhatsApp."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.models.notification import Notification
from app.models.todo import Todo
from app.models.user import AppUser
from app.services import mailer, todo_alerts, whatsapp
from app.services.notifications import run_notifications, send_due
from tests.integration.helpers import API, auth, set_org_currency, signed

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage", "budget.manage", "transaction.view_shadow"]
EVE = datetime(2027, 3, 9, 9, 0, tzinfo=UTC)  # the day before 10 Mar 2027, 09:00 UTC
DUE = "2027-03-10"


@pytest.fixture
def sent(monkeypatch):
    out = {"mail": [], "wa": []}

    async def deliver(to, subject, body, *, reply_to=None, from_name=None):
        out["mail"].append((to, subject, body))

    async def send_template(to, params, template=None):
        out["wa"].append((to, list(params), template))

    monkeypatch.setattr(mailer, "deliver", deliver)
    monkeypatch.setattr(whatsapp, "send_template", send_template)
    return out


@pytest.fixture
def wa_on(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "whatsapp_token", "t")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "1")
    monkeypatch.setattr(settings, "whatsapp_templates", {"todo_due": "todo_due_v1"})


async def _world(client):
    """An owner, an admin, and a member editing project Home; a shared folder in Home."""
    org = uuid.uuid4()
    tag = uuid.uuid4().hex[:6]
    subs = {"own": f"aown-{tag}", "adm": f"aadm-{tag}", "mem": f"amem-{tag}"}
    h = {
        "own": auth(signed(subs["own"], org_id=org, org_role="owner", permissions=OWNER)),
        "adm": auth(signed(subs["adm"], org_id=org, org_role="admin", permissions=OWNER)),
        "mem": auth(signed(subs["mem"], org_id=org, org_role="member", permissions=["transaction.create", "report.view"])),
    }
    await set_org_currency(client, h["own"])
    home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=h["own"])).json()["id"]
    ids = {k: (await client.get(f"{API}/me", headers=hh)).json()["id"] for k, hh in h.items()}
    r = await client.patch(f"{API}/members/{subs['mem']}/access", headers=h["own"],
                           json={"project_access": [{"project_id": home, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/todo-folders", json={"name": "Family", "project_id": home}, headers=h["own"])
    assert r.status_code == 201, r.text
    return subs, h, ids, home, r.json()["id"]


async def _add(client, h, title, folder=None, due=DUE, **extra):
    body = {"title": title, "due_on": due, **extra}
    if folder:
        body["folder_id"] = folder
    r = await client.post(f"{API}/todos", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _to(sent, sub):
    return [m for m in sent["mail"] if m[0] == f"{sub}@example.com"]


async def _user(sys_sessions, user_id, **values):
    async with sys_sessions() as s:
        await s.execute(update(AppUser).where(AppUser.id == uuid.UUID(user_id)).values(**values))
        await s.commit()


async def _statuses(sys_sessions):
    async with sys_sessions() as s:
        # email and WhatsApp rows only; the bell's in-app rows have their own tests below
        return [(r.user_id, r.channel, r.status) for r in (await s.execute(
            select(Notification).where(Notification.channel != "inapp"))).scalars()]


async def test_creator_is_emailed_the_day_before_at_nine(env, sent):
    client, _, _ = env
    subs, h, _ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "Pay rent")
    await run_notifications(EVE - timedelta(minutes=1))
    assert sent["mail"] == []
    await run_notifications(EVE)
    [(to, subject, body)] = sent["mail"]
    assert to == f"{subs['own']}@example.com"
    assert subject == "To-do due tomorrow: Pay rent"
    assert "Due: 10 Mar 2027" in body and "Organisation:" in body
    assert "\n--\nAutomated message from countpanda.com\n" in body
    assert f"{settings.frontend_base_url}/profile" in body and f"{settings.frontend_base_url}/todos" in body


async def test_creator_and_assignee_each_told_once(env, sent):
    client, _, _ = env
    subs, h, ids, _home, fam = await _world(client)
    await _add(client, h["own"], "Renew the FD", fam, assignee_id=ids["mem"])
    await run_notifications(EVE)
    await run_notifications(EVE + timedelta(minutes=15))
    assert len(_to(sent, subs["own"])) == 1 and len(_to(sent, subs["mem"])) == 1
    assert len(sent["mail"]) == 2


async def test_creator_who_is_the_assignee_gets_one(env, sent):
    client, _, _ = env
    subs, h, ids, _home, fam = await _world(client)
    await _add(client, h["own"], "Call the bank", fam, assignee_id=ids["own"])
    await run_notifications(EVE)
    assert len(sent["mail"]) == 1 and len(_to(sent, subs["own"])) == 1


async def test_an_owner_who_neither_made_nor_has_it_gets_nothing(env, sent):
    client, _, _ = env
    subs, h, ids, _home, fam = await _world(client)
    await _add(client, h["mem"], "Water the plants", fam)
    await run_notifications(EVE)
    assert _to(sent, subs["own"]) == [] and _to(sent, subs["adm"]) == []
    assert len(_to(sent, subs["mem"])) == 1


async def test_month_todo_told_on_the_last_day_of_the_month_before(env, sent):
    client, _, _ = env
    subs, h, _ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "File taxes", due="2027-04-01", due_is_month=True)
    await run_notifications(datetime(2027, 3, 30, 9, 0, tzinfo=UTC))
    assert sent["mail"] == []
    await run_notifications(datetime(2027, 3, 31, 9, 0, tzinfo=UTC))
    [(_to_, subject, body)] = sent["mail"]
    assert subject == "To-do due next month: File taxes" and "Due: Apr 2027" in body


async def test_nothing_on_or_after_the_target_date(env, sent):
    client, sys_sessions, _ = env
    _subs, h, _ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "Pay rent")
    await run_notifications(datetime(2027, 3, 10, 10, 0, tzinfo=UTC))
    assert sent["mail"] == [] and await _statuses(sys_sessions) == []


async def test_created_late_on_the_day_before_goes_at_the_next_run(env, sent):
    client, _, _ = env
    _subs, h, _ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "Pay rent")
    await run_notifications(datetime(2027, 3, 9, 18, 15, tzinfo=UTC))
    assert len(sent["mail"]) == 1


async def test_done_or_deleted_todo_is_cancelled(env, sent):
    client, sys_sessions, _ = env
    _subs, h, _ids, _home, _fam = await _world(client)
    done = await _add(client, h["own"], "Pay rent")
    gone = await _add(client, h["own"], "Buy milk")
    await todo_alerts.produce(EVE)
    assert (await client.patch(f"{API}/todos/{done['id']}", json={"done": True}, headers=h["own"])).status_code == 200
    assert (await client.delete(f"{API}/todos/{gone['id']}", headers=h["own"])).status_code == 204
    await send_due(EVE)
    assert sent["mail"] == []
    assert {st for _u, _c, st in await _statuses(sys_sessions)} == {"cancelled"}


async def test_redated_todo_is_cancelled_and_alerted_for_the_new_date(env, sent):
    client, sys_sessions, _ = env
    _subs, h, _ids, _home, _fam = await _world(client)
    t = await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(EVE)
    assert (await client.patch(f"{API}/todos/{t['id']}", json={"due_on": "2027-03-12"}, headers=h["own"])).status_code == 200
    await send_due(EVE)
    assert sent["mail"] == []
    await run_notifications(datetime(2027, 3, 11, 9, 0, tzinfo=UTC))
    [(_to_, _subject, body)] = sent["mail"]
    assert "Due: 12 Mar 2027" in body


async def test_reassigned_todo_tells_the_new_assignee_only(env, sent):
    client, sys_sessions, _ = env
    subs, h, ids, _home, fam = await _world(client)
    t = await _add(client, h["own"], "Renew the FD", fam, assignee_id=ids["mem"])
    await todo_alerts.produce(EVE)
    r = await client.patch(f"{API}/todos/{t['id']}", json={"assignee_id": ids["adm"]}, headers=h["own"])
    assert r.status_code == 200, r.text
    await run_notifications(EVE + timedelta(minutes=15))
    assert _to(sent, subs["mem"]) == []
    assert len(_to(sent, subs["adm"])) == 1 and len(_to(sent, subs["own"])) == 1


async def test_member_who_lost_the_project_is_not_told(env, sent):
    client, _, _ = env
    subs, h, ids, home, fam = await _world(client)
    await _add(client, h["mem"], "Water the plants", fam)
    await todo_alerts.produce(EVE)
    r = await client.patch(f"{API}/members/{subs['mem']}/access", headers=h["own"],
                           json={"project_access": [{"project_id": home, "access_level": "none"}]})
    assert r.status_code == 200, r.text
    await send_due(EVE)
    assert _to(sent, subs["mem"]) == []


async def test_email_alert_switched_off_cancels_the_queued_one(env, sent):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(EVE)
    await _user(sys_sessions, ids["own"], todo_alert_email=False)
    await send_due(EVE)
    assert sent["mail"] == [] and [st for _u, _c, st in await _statuses(sys_sessions)] == ["cancelled"]


async def test_nine_in_the_morning_local_time(env, sent):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], time_zone="Asia/Kolkata")
    await _add(client, h["own"], "Pay rent")
    await run_notifications(datetime(2027, 3, 9, 3, 29, tzinfo=UTC))
    assert sent["mail"] == []
    await run_notifications(datetime(2027, 3, 9, 3, 30, tzinfo=UTC))
    assert len(sent["mail"]) == 1


async def test_an_unknown_time_zone_counts_as_utc(env, sent):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], time_zone="Mars/Base")
    await _add(client, h["own"], "Pay rent")
    await run_notifications(EVE)
    assert len(sent["mail"]) == 1


async def test_title_with_a_newline_or_link_stays_one_line(env, sent, wa_on):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], whatsapp_number="+919800000001", whatsapp_opt_in_at=EVE - timedelta(days=1))
    t = await _add(client, h["own"], "Pay rent")
    async with sys_sessions() as s:
        await s.execute(update(Todo).where(Todo.id == uuid.UUID(t["id"])).values(title="Pay\nrent www.x.test"))
        await s.commit()
    await run_notifications(EVE)
    [(_to_, subject, _body)] = sent["mail"]
    assert "\n" not in subject and "\r" not in subject
    [(_n, params, _tpl)] = sent["wa"]
    assert all("\n" not in p for p in params)


async def test_notes_are_never_in_a_message(env, sent, wa_on):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], whatsapp_number="+919800000001", whatsapp_opt_in_at=EVE - timedelta(days=1))
    await _add(client, h["own"], "Pay rent", notes="NOTE-XYZ")
    await run_notifications(EVE)
    assert sent["mail"] and sent["wa"]
    assert all("NOTE-XYZ" not in s + b for _t, s, b in sent["mail"])
    assert all("NOTE-XYZ" not in " ".join(p) for _t, p, _x in sent["wa"])


async def test_whatsapp_only_with_number_opt_in_and_switch_on(env, sent, monkeypatch):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], whatsapp_number="+919800000001")
    await _add(client, h["own"], "Pay rent")
    await _add(client, h["own"], "Buy milk", due="2027-03-11")
    await _add(client, h["own"], "Call mum", due="2027-03-12")
    await run_notifications(EVE)  # WhatsApp switched off: nothing queued for it
    assert sent["wa"] == []
    assert {c for _u, c, _s in await _statuses(sys_sessions)} == {"email"}
    monkeypatch.setattr(settings, "whatsapp_enabled", True)
    monkeypatch.setattr(settings, "whatsapp_token", "t")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "1")
    monkeypatch.setattr(settings, "whatsapp_templates", {"todo_due": "todo_due_v1"})
    await run_notifications(datetime(2027, 3, 10, 9, 0, tzinfo=UTC))  # a number but no opt-in
    assert sent["wa"] == []
    await _user(sys_sessions, ids["own"], whatsapp_opt_in_at=EVE)
    await run_notifications(datetime(2027, 3, 11, 9, 0, tzinfo=UTC))
    [(to, params, template)] = sent["wa"]
    assert to == "+919800000001" and template == "todo_due_v1" and params[1] == "Call mum"


async def test_removing_the_opt_in_cancels_queued_whatsapp(env, sent, wa_on):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], whatsapp_number="+919800000001", whatsapp_opt_in_at=EVE - timedelta(days=1))
    await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(EVE)
    await _user(sys_sessions, ids["own"], whatsapp_opt_in_at=None)
    await send_due(EVE)
    assert sent["wa"] == [] and len(sent["mail"]) == 1


async def test_rows_hold_no_message_text(env, sent, wa_on):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], whatsapp_number="+919800000001", whatsapp_opt_in_at=EVE - timedelta(days=1))
    await _add(client, h["own"], "Zebra-Title-42", notes="secret notes")
    await run_notifications(EVE)
    async with sys_sessions() as s:
        rows = list((await s.execute(select(Notification))).scalars())
    assert len(rows) == 3  # email, WhatsApp, in-app
    for r in rows:
        for col in Notification.__table__.columns:
            value = getattr(r, col.key)
            assert not (isinstance(value, str) and ("Zebra" in value or "secret" in value)), col.key


async def test_an_erased_account_is_not_told(env, sent, wa_on):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], whatsapp_number="+919800000001", whatsapp_opt_in_at=EVE - timedelta(days=1))
    await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(EVE)
    # what the account-deletion webhook leaves behind
    await _user(sys_sessions, ids["own"], email=None, phone=None, display_name=None, whatsapp_number=None, whatsapp_opt_in_at=None)
    await send_due(EVE)
    assert sent["mail"] == [] and sent["wa"] == []
    assert {st for _u, _c, st in await _statuses(sys_sessions)} == {"cancelled"}


async def test_a_member_removed_after_queuing_is_not_told(env, sent):
    from app.models.enums import MemberStatus
    from app.models.household import HouseholdMember

    client, sys_sessions, _ = env
    subs, h, ids, _home, fam = await _world(client)
    await _add(client, h["own"], "Renew the FD", fam, assignee_id=ids["mem"])
    await todo_alerts.produce(EVE)
    async with sys_sessions() as s:
        await s.execute(update(HouseholdMember).where(HouseholdMember.user_id == uuid.UUID(ids["mem"]))
                        .values(status=MemberStatus.suspended))
        await s.commit()
    await send_due(EVE)
    assert _to(sent, subs["mem"]) == [] and len(_to(sent, subs["own"])) == 1


async def test_a_time_zone_that_is_a_folder_name_counts_as_utc(env, sent):
    """'America' names a folder of zones, not a zone: opening it raises OSError, which must not stop the run."""
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], time_zone="America")
    await _user(sys_sessions, ids["adm"], time_zone="America")
    await _add(client, h["own"], "Pay rent")
    await _add(client, h["adm"], "Buy milk")
    await run_notifications(EVE)
    assert len(sent["mail"]) == 2


async def test_account_deletion_forgets_addresses_and_stops_queued_alerts(env, sent):
    from app.api import webhooks

    client, sys_sessions, _ = env
    subs, h, ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "Pay rent")
    await run_notifications(EVE)  # sent, with the address recorded
    await _add(client, h["own"], "Buy milk", due="2027-03-11")
    await todo_alerts.produce(datetime(2027, 3, 10, 9, 0, tzinfo=UTC))  # queued
    await webhooks._on_user_deleted({"user_id": subs["own"]}, datetime.now(UTC))
    async with sys_sessions() as s:
        rows = list((await s.execute(select(Notification))).scalars())
    assert len(rows) == 4  # each to-do: email + in-app
    assert all(r.to_address is None for r in rows)
    assert sorted(r.status for r in rows) == ["cancelled", "cancelled", "sent", "sent"]


# --- in-app (the bell) -----------------------------------------------------------------------------

async def _rows(sys_sessions):
    async with sys_sessions() as s:
        return (await s.execute(select(Notification).order_by(Notification.channel))).scalars().all()


async def test_inapp_row_queued_with_email(env, sent):
    client, sys_sessions, _ = env
    _subs, h, _ids, _home, _fam = await _world(client)
    await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(EVE)
    email, inapp = await _rows(sys_sessions)
    assert (email.channel, inapp.channel) == ("email", "inapp")
    assert email.send_at == inapp.send_at
    assert email.dedupe_key != inapp.dedupe_key


def test_erased_account_gets_no_inapp_channel():
    erased = AppUser(email=None, todo_alert_email=True, todo_alert_whatsapp=True, todo_alert_inapp=True)
    assert todo_alerts.channels_for(erased) == []
    live = AppUser(email="a@example.com", todo_alert_email=False, todo_alert_whatsapp=False, todo_alert_inapp=True)
    assert todo_alerts.channels_for(live) == ["inapp"]


async def test_inapp_row_marked_sent_without_mail(env, sent):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], todo_alert_email=False)
    await _add(client, h["own"], "Pay rent")
    await run_notifications(EVE)
    (row,) = await _rows(sys_sessions)
    assert row.channel == "inapp" and row.status == "sent" and row.to_address is None
    assert sent["mail"] == [] and sent["wa"] == []


async def test_inapp_off_no_row(env, sent):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], todo_alert_inapp=False)
    await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(EVE)
    assert [r.channel for r in await _rows(sys_sessions)] == ["email"]


async def test_inapp_follows_local_nine(env, sent):
    client, sys_sessions, _ = env
    _subs, h, ids, _home, _fam = await _world(client)
    await _user(sys_sessions, ids["own"], time_zone="Asia/Kolkata")
    await _add(client, h["own"], "Pay rent")
    await todo_alerts.produce(datetime(2027, 3, 9, 3, 29, tzinfo=UTC))
    assert await _rows(sys_sessions) == []
    await todo_alerts.produce(datetime(2027, 3, 9, 3, 31, tzinfo=UTC))
    assert sorted(r.channel for r in await _rows(sys_sessions)) == ["email", "inapp"]
