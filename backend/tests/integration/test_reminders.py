"""Daily email digest of what falls due: who gets it, what is in it, and how often.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.services import mailer
from app.services.reminders import entry_amount, run_reminders
from tests.integration.helpers import API, TEST_DB_URL, add_rate, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage", "budget.manage", "transaction.view_shadow"]
MORNING = datetime.now(UTC).replace(hour=8, minute=0, second=0, microsecond=0)


@pytest.fixture
def mails(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


async def _org_with_bill(client, *, due_in: int = 2):
    org = uuid.uuid4()
    sub = f"rem-{uuid.uuid4().hex[:6]}"
    own = auth(signed(sub, org_id=org, org_role="owner", permissions=OWNER))
    await set_org_currency(client, own)
    home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=own)).json()["id"]
    shop = (await client.post(f"{API}/projects", json={"name": "Shop"}, headers=own)).json()["id"]
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    for name, project in (("Rent", home), ("Shop electricity", shop)):
        r = await client.post(f"{API}/recurring", headers=own, json={
            "name": name, "project_id": project, "currency": "INR", "kind": "bill", "frequency": "monthly",
            "start_date": (MORNING.date() + timedelta(days=due_in)).isoformat(),
            "lines": [{"account_id": codes["5100"], "direction": "debit", "amount": "1200"},
                      {"account_id": codes["1110"], "direction": "credit", "amount": "1200"}],
        })
        assert r.status_code == 201, r.text
    return org, sub, own, home, shop


def test_entry_amount_sums_debits():
    assert str(entry_amount([{"direction": "debit", "amount": "10"}, {"direction": "credit", "amount": "10"}])) == "10"
    assert entry_amount([{"direction": "debit", "amount": None}]) is None


async def test_owner_gets_one_digest_a_day(env, mails):
    client, _, _ = env
    _org, sub, *_ = await _org_with_bill(client)
    await run_reminders(MORNING)
    mine = [m for m in mails if m[0] == f"{sub}@example.com"]
    assert len(mine) == 1
    assert "Rent" in mine[0][2] and "Shop electricity" in mine[0][2] and "1,200.00" in mine[0][2]
    await run_reminders(MORNING + timedelta(hours=3))
    assert len([m for m in mails if m[0] == f"{sub}@example.com"]) == 1


async def test_nothing_before_the_morning_or_outside_the_window(env, mails):
    client, _, _ = env
    _org, sub, *_ = await _org_with_bill(client, due_in=6)
    await run_reminders(MORNING.replace(hour=5))
    assert not [m for m in mails if m[0] == f"{sub}@example.com"]
    await run_reminders(MORNING)  # 6 days away, default window is 3
    assert not [m for m in mails if m[0] == f"{sub}@example.com"]


async def test_turning_reminders_off_and_a_longer_window(env, mails):
    client, _, _ = env
    _org, sub, own, *_ = await _org_with_bill(client, due_in=6)
    r = await client.put(f"{API}/me/reminders", json={"days_before": 7}, headers=own)
    assert r.status_code == 200 and r.json() == {"days_before": 7, "default": False}
    await run_reminders(MORNING)
    assert len([m for m in mails if m[0] == f"{sub}@example.com"]) == 1
    await client.put(f"{API}/me/reminders", json={"days_before": 0}, headers=own)
    await run_reminders(MORNING + timedelta(days=1))
    assert len([m for m in mails if m[0] == f"{sub}@example.com"]) == 1
    assert (await client.put(f"{API}/me/reminders", json={"days_before": 5}, headers=own)).status_code == 422


async def test_members_hear_only_about_their_projects(env, mails):
    client, _, _ = env
    org, _sub, own, home, _shop = await _org_with_bill(client)
    msub = f"mem-{uuid.uuid4().hex[:6]}"
    mem = auth(signed(msub, org_id=org, org_role="member", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me/reminders", headers=mem)).json() == {"days_before": 0, "default": True}
    await client.get(f"{API}/me", headers=mem)
    r = await client.patch(f"{API}/members/{msub}/access", headers=own,
                           json={"project_access": [{"project_id": home, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=mem)
    await run_reminders(MORNING)
    body = next(b for to, _s, b in mails if to == f"{msub}@example.com")
    assert "Rent" in body and "Shop electricity" not in body


async def _lend(client, own, project, cash, **body):
    base = {"person": "Ravi", "project_id": project, "currency": "INR", "lent_on": (MORNING.date() - timedelta(days=60)).isoformat(),
            "amount": "5000", "pay_account_id": cash}
    r = await client.post(f"{API}/lendings", json=base | body, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def _cash(client, own):
    return next(a["id"] for a in (await client.get(f"{API}/accounts", headers=own)).json() if a["code"] == "1110")


def _mine(mails, sub):
    return [m for m in mails if m[0] == f"{sub}@example.com"]


async def test_digest_lists_money_lent_due_soon(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _lend(client, own, home, cash, due_on=(MORNING.date() + timedelta(days=2)).isoformat())
    await run_reminders(MORNING)
    body = _mine(mails, sub)[0][2]
    assert "Money lent to Ravi" in body and "5,000.00 INR" in body and "overdue" not in body


async def test_digest_lists_overdue_weekly(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    fixed = datetime(2026, 12, 14, 8, tzinfo=UTC)
    await _lend(client, own, home, cash, lent_on="2026-06-01", due_on="2026-12-07")
    await run_reminders(fixed)  # due + 7
    body = _mine(mails, sub)[0][2]
    assert "Money lent to Ravi, overdue since 7 Dec (Home)" in body
    mails.clear()
    await run_reminders(fixed + timedelta(days=1))  # due + 8
    assert "Money lent" not in "".join(m[2] for m in _mine(mails, sub))


async def test_settled_loan_not_listed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    ln = await _lend(client, own, home, cash, due_on=(MORNING.date() + timedelta(days=1)).isoformat())
    r = await client.post(f"{API}/lendings/{ln['id']}/entries", headers=own, json={
        "kind": "repay", "on": MORNING.date().isoformat(), "principal": "5000", "pay_account_id": cash})
    assert r.status_code == 201, r.text
    await run_reminders(MORNING)
    assert "Money lent" not in _mine(mails, sub)[0][2]


async def test_member_without_project_access_does_not_see_it(env, mails):
    client, _, _ = env
    org, _sub, own, home, shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    due = (MORNING.date() + timedelta(days=1)).isoformat()
    await _lend(client, own, shop, cash, person="Shopper", due_on=due)
    await _lend(client, own, home, cash, person="Homer", due_on=due)
    msub = f"mem-{uuid.uuid4().hex[:6]}"
    mem = auth(signed(msub, org_id=org, org_role="member", permissions=["transaction.create", "report.view"]))
    await client.get(f"{API}/me", headers=mem)
    r = await client.patch(f"{API}/members/{msub}/access", headers=own,
                           json={"project_access": [{"project_id": home, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=mem)
    await run_reminders(MORNING)
    body = _mine(mails, msub)[0][2]
    assert "Money lent to Homer" in body and "Shopper" not in body


async def test_loan_due_after_the_window_is_not_listed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _lend(client, own, home, cash, due_on=(MORNING.date() + timedelta(days=4)).isoformat())
    await run_reminders(MORNING)
    assert "Money lent" not in _mine(mails, sub)[0][2]


async def test_overdue_loan_in_a_hidden_project_is_hidden(env, mails):
    client, _, _ = env
    org, _sub, own, home, shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _lend(client, own, shop, cash, person="Shopper", due_on=(MORNING.date() - timedelta(days=14)).isoformat())
    msub = f"mem-{uuid.uuid4().hex[:6]}"
    mem = auth(signed(msub, org_id=org, org_role="member", permissions=["transaction.create", "report.view"]))
    await client.get(f"{API}/me", headers=mem)
    r = await client.patch(f"{API}/members/{msub}/access", headers=own,
                           json={"project_access": [{"project_id": home, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=mem)
    await run_reminders(MORNING)
    assert "Shopper" not in _mine(mails, msub)[0][2]
    assert "Money lent to Shopper, overdue since" in _mine(mails, _sub)[0][2]  # control: the owner does see it


async def test_money_lent_only_for_members_who_could_open_it(env, mails):
    """F5: a viewer without full amounts does not get the money-lent line; a member with entry rights does."""
    client, _, _ = env
    org, _sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _lend(client, own, home, cash, person="Homer", due_on=(MORNING.date() + timedelta(days=1)).isoformat())
    subs = {}
    for role, perms in (("viewer", ["report.view"]), ("member", ["transaction.create", "report.view"])):
        sub = f"{role[:3]}-{uuid.uuid4().hex[:6]}"
        h = auth(signed(sub, org_id=org, org_role=role, permissions=perms))
        await client.get(f"{API}/me", headers=h)
        r = await client.patch(f"{API}/members/{sub}/access", headers=own,
                               json={"project_access": [{"project_id": home, "access_level": "viewer"}]})
        assert r.status_code == 200, r.text
        await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=h)
        subs[role] = sub
    await run_reminders(MORNING)
    viewer_body = _mine(mails, subs["viewer"])[0][2]
    assert "Rent" in viewer_body and "Money lent" not in viewer_body
    assert "Money lent to Homer" in _mine(mails, subs["member"])[0][2]


async def _fd(client, own, project, cash, **over):
    deposit = {"deposit_ref": "SBI 1234", "start_date": (MORNING.date() - timedelta(days=60)).isoformat(),
               "maturity_date": (MORNING.date() + timedelta(days=1)).isoformat(), "rate": "7.2", "compounding": "quarterly",
               "interest_mode": "kept", "amount": "100000", "pay_account_id": cash}
    deposit.update(over.pop("deposit", {}))
    body = {"name": "SBI FD", "kind": "fixed_deposit", "project_id": project, "currency": "INR", "deposit": deposit} | over
    r = await client.post(f"{API}/holdings", json=body, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def test_digest_lists_deposit_maturity_and_overdue_interest_every_day(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _fd(client, own, home, cash)
    await run_reminders(MORNING)
    body = _mine(mails, sub)[0][2]
    assert "SBI FD: matures" in body and "overdue" not in body
    matures = next(ln for ln in body.splitlines() if "SBI FD: matures" in ln)
    assert ", ≈ " in matures and "Rent" in body and "≈" not in next(ln for ln in body.splitlines() if "Rent" in ln)

    _org2, sub2, own2, home2, _ = await _org_with_bill(client)
    cash2 = await _cash(client, own2)
    fixed = datetime(2026, 12, 14, 8, tzinfo=UTC)
    await _fd(client, own2, home2, cash2, deposit={"start_date": "2026-09-11", "maturity_date": "2027-09-11"})
    for day in (0, 1):
        await run_reminders(fixed + timedelta(days=day))
        mine = _mine(mails, sub2)
        assert len(mine) == day + 1
        assert "SBI FD: interest to confirm, waiting since" in mine[day][2], mine[day][2]
        assert "≈ 1,800.00" in mine[day][2]  # an estimate until the bank's figure is confirmed


async def test_deposit_lines_only_for_members_who_could_open_them(env, mails):
    client, _, _ = env
    org, _sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _fd(client, own, home, cash, name="Homer FD")
    subs = {}
    for role, perms in (("viewer", ["report.view"]), ("member", ["transaction.create", "report.view"])):
        sub = f"{role[:3]}-{uuid.uuid4().hex[:6]}"
        h = auth(signed(sub, org_id=org, org_role=role, permissions=perms))
        await client.get(f"{API}/me", headers=h)
        r = await client.patch(f"{API}/members/{sub}/access", headers=own,
                               json={"project_access": [{"project_id": home, "access_level": "viewer"}]})
        assert r.status_code == 200, r.text
        await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=h)
        subs[role] = sub
    await run_reminders(MORNING)
    viewer_body = _mine(mails, subs["viewer"])[0][2]
    assert "Rent" in viewer_body and "Homer FD" not in viewer_body
    assert "Homer FD: matures" in _mine(mails, subs["member"])[0][2]


async def test_digest_lists_a_failed_instalment_every_day(env, mails):
    client, sysdb, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    fixed = datetime(2026, 12, 14, 8, tzinfo=UTC)
    rd = await _fd(client, own, home, cash, name="Mine RD", kind="recurring_deposit",
                   deposit={"start_date": "2026-11-01", "maturity_date": "2027-05-01", "instalment": "1000", "amount": "1000"})
    async with sysdb() as s:
        await s.execute(text("UPDATE deposit_event SET last_error = 'no such account' WHERE kind = 'instalment' AND due_date = '2026-12-01' AND holding_id = CAST(:h AS uuid)"), {"h": rd["id"]})
        await s.commit()
    for day in (0, 1):
        await run_reminders(fixed + timedelta(days=day))
        mine = _mine(mails, sub)
        assert len(mine) == day + 1
        assert "Mine RD: RD instalment failed, waiting since" in mine[day][2], mine[day][2]
        assert "1,000.00" in mine[day][2]
    up = (await client.get(f"{API}/deposits/upcoming", headers=own)).json()
    assert [(x["kind"], x["last_error"]) for x in up if x["holding_id"] == rd["id"] and x["due_date"] == "2026-12-01"] == [("instalment", "no such account")]


# ---- to-dos in the digest ------------------------------------------------------------------------

async def _todo_world(client):
    """An owner and an admin (both hear 3 days ahead by default), and a member editing Home who opted in."""
    org = uuid.uuid4()
    tag = uuid.uuid4().hex[:6]
    subs = {"own": f"town-{tag}", "adm": f"tadm-{tag}", "mem": f"tmem-{tag}"}
    own = auth(signed(subs["own"], org_id=org, org_role="owner", permissions=OWNER))
    adm = auth(signed(subs["adm"], org_id=org, org_role="admin", permissions=OWNER))
    mem = auth(signed(subs["mem"], org_id=org, org_role="member", permissions=["transaction.create", "report.view"]))
    await set_org_currency(client, own)
    home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=own)).json()["id"]
    ids = {k: (await client.get(f"{API}/me", headers=h)).json()["id"] for k, h in (("own", own), ("adm", adm), ("mem", mem))}
    r = await client.patch(f"{API}/members/{subs['mem']}/access", headers=own,
                           json={"project_access": [{"project_id": home, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=mem)
    return subs, {"own": own, "adm": adm, "mem": mem}, ids, home


async def _add(client, h, title, folder=None, days=1, **extra):
    body = {"title": title, "due_on": (MORNING.date() + timedelta(days=days)).isoformat(), **extra}
    if folder:
        body["folder_id"] = folder
    r = await client.post(f"{API}/todos", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def _shared(client, h, home):
    r = await client.post(f"{API}/todo-folders", json={"name": "Family", "project_id": home}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _body(mails, sub):
    got = _mine(mails, sub)
    return got[0][2] if got else ""


async def test_only_me_todo_is_emailed_to_its_creator_only(env, mails):
    client, _, _ = env
    subs, h, _ids, _home = await _todo_world(client)
    await _add(client, h["own"], "Visit Sharmistha Masi")
    await run_reminders(MORNING)
    assert "To-do: Visit Sharmistha Masi" in _body(mails, subs["own"])
    assert "Sharmistha" not in _body(mails, subs["adm"])
    assert "Sharmistha" not in _body(mails, subs["mem"])


async def test_shared_todo_for_one_person(env, mails):
    client, _, _ = env
    subs, h, ids, home = await _todo_world(client)
    fam = await _shared(client, h["own"], home)
    await _add(client, h["own"], "Renew the FD", fam, assignee_id=ids["mem"])
    await _add(client, h["own"], "Pay school fees", fam)
    await run_reminders(MORNING)
    assert "Renew the FD" in _body(mails, subs["mem"]) and "Renew the FD" not in _body(mails, subs["own"])
    for who in ("own", "adm", "mem"):
        assert "Pay school fees" in _body(mails, subs[who])


async def test_overdue_todo_stops_after_seven_days(env, mails):
    client, _, _ = env
    subs, h, _ids, _home = await _todo_world(client)
    await _add(client, h["own"], "Seven days late", days=-7)
    await _add(client, h["own"], "Eight days late", days=-8)
    await run_reminders(MORNING)
    body = _body(mails, subs["own"])
    assert "To-do: Seven days late, overdue since" in body and "Eight days late" not in body


async def test_undated_and_done_todos_are_never_emailed(env, mails):
    client, _, _ = env
    subs, h, _ids, _home = await _todo_world(client)
    r = await client.post(f"{API}/todos", json={"title": "Sindhudurg next winter"}, headers=h["own"])
    assert r.status_code == 201
    done = await _add(client, h["own"], "Already done")
    await client.patch(f"{API}/todos/{done['id']}", json={"done": True}, headers=h["own"])
    await _add(client, h["own"], "Still to do")
    await run_reminders(MORNING)
    body = _body(mails, subs["own"])
    assert "Still to do" in body and "Sindhudurg" not in body and "Already done" not in body


async def test_todo_notes_are_never_in_the_email(env, mails):
    client, _, _ = env
    subs, h, _ids, _home = await _todo_world(client)
    await _add(client, h["own"], "Car papers", notes="secret locker code")
    await run_reminders(MORNING)
    body = _body(mails, subs["own"])
    assert "Car papers" in body and "secret" not in body


async def test_month_todo_is_listed_all_month_and_overdue_only_after_it(env, mails):
    client, _, _ = env
    subs, h, _ids, _home = await _todo_world(client)
    r = await client.post(f"{API}/todos", json={"title": "Car service", "due_on": "2027-03-01", "due_is_month": True},
                          headers=h["own"])
    assert r.status_code == 201
    at = lambda y, m, d: MORNING.replace(year=y, month=m, day=d)  # noqa: E731
    await run_reminders(at(2027, 3, 20))
    body = _body(mails, subs["own"])
    assert "To-do: Car service (Mar 2027)" in body and "overdue" not in body
    mails.clear()
    await run_reminders(at(2027, 4, 7))
    assert "To-do: Car service (Mar 2027), overdue since 31 Mar" in _body(mails, subs["own"])
    mails.clear()
    await run_reminders(at(2027, 4, 8))
    assert "Car service" not in _body(mails, subs["own"])


async def test_todo_for_someone_who_lost_access_goes_to_everyone(env, mails):
    client, _, _ = env
    subs, h, ids, home = await _todo_world(client)
    fam = await _shared(client, h["own"], home)
    await _add(client, h["own"], "Renew the FD", fam, assignee_id=ids["mem"])
    r = await client.patch(f"{API}/members/{subs['mem']}/access", headers=h["own"],
                           json={"project_access": [{"project_id": home, "access_level": "none"}]})
    assert r.status_code == 200, r.text
    await run_reminders(MORNING)
    assert "Renew the FD" in _body(mails, subs["own"]) and "Renew the FD" in _body(mails, subs["adm"])
    assert "Renew the FD" not in _body(mails, subs["mem"])


async def _member_on_home(client, org, own, home, role, perms):
    sub = f"{role[:3]}-{uuid.uuid4().hex[:6]}"
    h = auth(signed(sub, org_id=org, org_role=role, permissions=perms))
    await client.get(f"{API}/me", headers=h)
    r = await client.patch(f"{API}/members/{sub}/access", headers=own,
                           json={"project_access": [{"project_id": home, "access_level": "viewer"}]})
    assert r.status_code == 200, r.text
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=h)
    return sub


async def _lent_world(client):
    org, _sub, own, home, _shop = await _org_with_bill(client)
    cash = await _cash(client, own)
    await _lend(client, own, home, cash, person="Homer", due_on=(MORNING.date() + timedelta(days=1)).isoformat())
    return org, own, home


async def test_a_role_narrowed_in_authyantra_drops_money_lent_lines(env, mails):
    """The org took "enter transactions" away from its Member role: the app hides money lent, so must the email."""
    client, _, _ = env
    org, own, home = await _lent_world(client)
    sub = await _member_on_home(client, org, own, home, "member", ["report.view"])
    await run_reminders(MORNING)
    body = _mine(mails, sub)[0][2]
    assert "Rent" in body and "Money lent" not in body


async def test_a_grant_wider_than_the_role_is_capped_by_it(env, mails):
    client, _, _ = env
    org, own, home = await _lent_world(client)
    sub = await _member_on_home(client, org, own, home, "viewer", ["report.view", "transaction.create"])
    await run_reminders(MORNING)
    assert "Money lent" not in _mine(mails, sub)[0][2]


async def test_a_member_with_nothing_saved_falls_back_to_the_role(env, mails):
    client, sysdb, _ = env
    org, own, home = await _lent_world(client)
    sub = await _member_on_home(client, org, own, home, "member", ["report.view"])
    async with sysdb() as s:
        await s.execute(text(
            "UPDATE household_member SET token_permissions = NULL "
            "WHERE user_id = (SELECT id FROM app_user WHERE auth_subject = :s)"), {"s": sub})
        await s.commit()
    await run_reminders(MORNING)
    assert "Money lent to Homer" in _mine(mails, sub)[0][2]


async def test_permissions_are_saved_on_each_visit_when_they_change(env, mails):
    client, sysdb, _ = env
    org, own, home = await _lent_world(client)
    sub = await _member_on_home(client, org, own, home, "member", ["report.view"])
    h = auth(signed(sub, org_id=org, org_role="member", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sysdb() as s:
        saved = (await s.execute(text(
            "SELECT token_permissions FROM household_member "
            "WHERE user_id = (SELECT id FROM app_user WHERE auth_subject = :s)"), {"s": sub})).scalar_one()
    assert sorted(saved) == ["report.view", "transaction.create"]
    await run_reminders(MORNING)
    assert "Money lent to Homer" in _mine(mails, sub)[0][2]


async def test_a_deleted_projects_folder_is_emailed_to_its_maker_only(env, mails):
    """A shared folder whose project was deleted counts as Only me: its maker still hears, labelled so."""
    client, sysdb, _ = env
    subs, h, _ids, home = await _todo_world(client)
    fam = await _shared(client, h["mem"], home)
    await _add(client, h["mem"], "Fix the gate", fam)
    async with sysdb() as s:
        await s.execute(text("UPDATE project SET deleted_at = now() WHERE id = :p"), {"p": home})
        await s.commit()
    await run_reminders(MORNING)
    mine = _body(mails, subs["mem"])
    assert "To-do: Fix the gate (Only me)" in mine
    assert "Home" not in mine.split("Open CountPanda")[0]
    for who in ("own", "adm"):
        assert "Fix the gate" not in _body(mails, who)


# --- credit card payments ---------------------------------------------------------------------------


async def _card(client, own, *, due: "date", statement_offset: int | None = 20, percent: str | None = "5"):
    """A card due on ``due``'s day, with its statement ``statement_offset`` days before that."""
    from datetime import timedelta as td
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    details = {"kind": "card", "due_day": due.day}
    if statement_offset is not None:
        details["statement_day"] = (due - td(days=statement_offset)).day
    if percent:
        details["min_due_percent"] = percent
    r = await client.post(f"{API}/accounts", json={"name": "Visa", "parent_account_id": codes["2100"], "details": details}, headers=own)
    assert r.status_code == 201, r.text
    return r.json()["id"], codes


async def _move(client, own, project, debit, credit, amount, day, primary=None, currency="INR"):
    line = {"amount": amount} if primary is None else {"amount": amount, "split_mode": "absolute", "split_primary": primary}
    r = await client.post(f"{API}/transactions", headers=own, json={
        "project_id": project, "date": day.isoformat(), "currency": currency, "status": "posted",
        "lines": [{"account_id": debit, "direction": "debit", **line}, {"account_id": credit, "direction": "credit", **line}]})
    assert r.status_code == 201, r.text


def _card_mail(mails, sub):
    return next(b for to, _s, b in mails if to == f"{sub}@example.com")


async def test_card_payment_in_the_digest(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    stmt = due - timedelta(days=20)
    await _move(client, own, home, codes["5100"], card, "3200", stmt - timedelta(days=5))
    await _move(client, own, home, card, codes["1110"], "1000", stmt + timedelta(days=2))
    await _move(client, own, home, codes["5100"], card, "450", stmt + timedelta(days=3))
    await run_reminders(MORNING)
    body = _card_mail(mails, sub)
    assert "Visa payment due (Card), statement 3,200.00 INR, paid 1,000.00, left 2,200.00, minimum ≈ 110.00" in body


async def test_paid_card_is_not_listed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    stmt = due - timedelta(days=20)
    await _move(client, own, home, codes["5100"], card, "3200", stmt - timedelta(days=5))
    await _move(client, own, home, card, codes["1110"], "3000", stmt + timedelta(days=2))
    await _move(client, own, home, card, codes["5100"], "200", stmt + timedelta(days=3))  # a refund counts as paid
    await run_reminders(MORNING)
    assert "Visa" not in _card_mail(mails, sub)


async def test_card_without_statement_day_shows_owed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due, statement_offset=None, percent=None)
    await _move(client, own, home, codes["5100"], card, "700", MORNING.date() - timedelta(days=3))
    await run_reminders(MORNING)
    assert "Visa payment due (Card), owed 700.00 INR" in _card_mail(mails, sub)


async def test_unpaid_card_stays_a_week_overdue(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() - timedelta(days=3)
    card, codes = await _card(client, own, due=due)
    await _move(client, own, home, codes["5100"], card, "900", due - timedelta(days=25))
    await run_reminders(MORNING)
    assert "Visa payment due (Card), statement 900.00 INR, left 900.00, minimum ≈ 45.00, overdue since" in _card_mail(mails, sub)
    mails.clear()
    await run_reminders(MORNING + timedelta(days=5))  # 8 days after the due date
    assert all("Visa" not in b for _t, _s, b in mails)


async def test_card_lines_only_for_people_who_see_every_project(env, mails):
    client, _, _ = env
    org, _sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    await _move(client, own, home, codes["5100"], card, "3200", due - timedelta(days=25))
    msub = f"mem-{uuid.uuid4().hex[:6]}"
    mem = auth(signed(msub, org_id=org, org_role="member", permissions=["transaction.create", "report.view"]))
    await client.get(f"{API}/me", headers=mem)
    r = await client.patch(f"{API}/members/{msub}/access", headers=own,
                           json={"project_access": [{"project_id": home, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=mem)
    await run_reminders(MORNING)
    body = _card_mail(mails, msub)
    assert "Rent" in body and "Visa" not in body


async def test_card_amounts_follow_hidden_visibility(env, mails):
    client, _, _ = env
    org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    await _move(client, own, home, codes["5100"], card, "3200", due - timedelta(days=25), primary="200")
    asub = f"adm-{uuid.uuid4().hex[:6]}"
    adm = auth(signed(asub, org_id=org, org_role="admin", permissions=["transaction.create", "report.view", "account.manage"]))
    await client.get(f"{API}/me", headers=adm)
    await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=adm)
    await run_reminders(MORNING)
    assert "statement 3,200.00" in _card_mail(mails, sub)
    body = _card_mail(mails, asub)
    assert "statement 200.00 INR" in body and "3,200" not in body and "3,000" not in body



async def test_statement_not_yet_issued_shows_owed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due, statement_offset=1, percent=None)  # statement tomorrow
    await _move(client, own, home, codes["5100"], card, "500", MORNING.date() - timedelta(days=3))
    await run_reminders(MORNING)
    body = _card_mail(mails, sub)
    assert "Visa payment due (Card), owed 500.00 INR" in body and "statement" not in body


async def test_card_without_due_day_is_not_listed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    await _move(client, own, home, codes["5100"], card, "900", due - timedelta(days=25))
    r = await client.patch(f"{API}/accounts/{card}", headers=own, json={"details": {"kind": "card"}})
    assert r.status_code == 200, r.text
    await run_reminders(MORNING)
    assert "Visa" not in _card_mail(mails, sub)


async def test_card_heading_is_not_listed(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    await _move(client, own, home, codes["5100"], card, "900", due - timedelta(days=25))
    r = await client.post(f"{API}/accounts", json={"name": "Visa addon", "parent_account_id": card}, headers=own)
    assert r.status_code == 201, r.text
    await run_reminders(MORNING)
    assert "Visa payment" not in _card_mail(mails, sub)


async def test_a_card_error_does_not_stop_the_email(env, mails, monkeypatch):
    from app.services import reminders

    async def broken(*_a, **_k):
        raise RuntimeError("card figures failed")

    monkeypatch.setattr(reminders, "card_dues", broken)
    client, _, _ = env
    _org, sub, _own, _home, _shop = await _org_with_bill(client)
    await run_reminders(MORNING)
    assert "Rent" in _card_mail(mails, sub)


async def test_a_card_database_error_does_not_stop_other_emails(env, mails, monkeypatch):
    from app.services import reminders

    async def broken(s, *_a, **_k):
        await s.execute(text("select 1/0"))  # leaves a failed statement on the shared session

    monkeypatch.setattr(reminders, "card_dues", broken)
    client, _, _ = env
    org, sub, own, _home, _shop = await _org_with_bill(client)
    asub = f"adm-{uuid.uuid4().hex[:6]}"
    adm = auth(signed(asub, org_id=org, org_role="admin", permissions=["transaction.create", "report.view"]))
    await client.get(f"{API}/me", headers=adm)
    await run_reminders(MORNING)
    assert "Rent" in _card_mail(mails, sub) and "Rent" in _card_mail(mails, asub)


async def test_a_paid_off_foreign_purchase_leaves_the_card_line_alone(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    stmt = due - timedelta(days=20)
    await add_rate(client, own, "USD", "INR", "83", (stmt - timedelta(days=60)).isoformat())
    await _move(client, own, home, codes["5100"], card, "3200", stmt - timedelta(days=5))
    await _move(client, own, home, codes["5100"], card, "100", stmt - timedelta(days=40), currency="USD")
    await _move(client, own, home, card, codes["1110"], "100", stmt - timedelta(days=30), currency="USD")
    await _move(client, own, home, codes["5100"], card, "60", stmt + timedelta(days=2), currency="USD")  # after the statement
    await run_reminders(MORNING)
    body = _card_mail(mails, sub)
    assert "Visa payment due (Card), statement 3,200.00 INR, left 3,200.00, minimum ≈ 160.00" in body
    assert "several currencies" not in body and "USD" not in body


async def test_each_currency_still_owed_gets_its_own_card_line(env, mails):
    client, _, _ = env
    _org, sub, own, home, _shop = await _org_with_bill(client)
    due = MORNING.date() + timedelta(days=2)
    card, codes = await _card(client, own, due=due)
    stmt = due - timedelta(days=20)
    await add_rate(client, own, "USD", "INR", "83", (stmt - timedelta(days=60)).isoformat())
    await _move(client, own, home, codes["5100"], card, "3200", stmt - timedelta(days=5))
    await _move(client, own, home, codes["5100"], card, "100", stmt - timedelta(days=5), currency="USD")
    await _move(client, own, home, card, codes["1110"], "40", stmt + timedelta(days=1), currency="USD")
    await run_reminders(MORNING)
    body = _card_mail(mails, sub)
    assert "Visa payment due (Card), statement 3,200.00 INR, left 3,200.00, minimum ≈ 160.00" in body
    assert "Visa payment due (Card), statement 100.00 USD, paid 40.00, left 60.00, minimum ≈ 3.00" in body
    assert "several currencies" not in body



# --- reminders to people who owe you: the one-time "ended" note ----------------------------------------


async def _ended_rent(client, sys_sessions, monkeypatch):
    """A tenant's switched-on setup (set up by the owner) whose Final limit was reached for 6 Nov."""
    from sqlalchemy import select, update

    from app.models.debtor import Debtor
    from tests.integration.test_debt_reminders import RENT_DUE, _org, _rent_account, _switch_on

    own, b, email = await _org(client, sys_sessions)
    acc = await _rent_account(client, own, b)
    await _switch_on(client, own, acc, monkeypatch)
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(acc)).values(ended_for=RENT_DUE, ended_noted=False))
        d = (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(acc)))).scalar_one()
        await s.commit()
    return own, acc, email, d


async def _noted(sys_sessions, debtor_id) -> bool:
    from sqlalchemy import select

    from app.models.debtor import Debtor

    async with sys_sessions() as s:
        return (await s.execute(select(Debtor.ended_noted).where(Debtor.id == debtor_id))).scalar_one()


ENDED = "Reminders to Kofi have ended: the final reminders went and 100.00 USD is still owed."


async def test_morning_email_says_reminders_ended_once(env, mails, monkeypatch):
    from datetime import date

    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    _own, _acc, email, d = await _ended_rent(client, sys_sessions, monkeypatch)
    day = date(2026, 12, 20)
    await run_reminders(at(day, 6))  # before the morning: nothing, and the note waits
    assert [m for m in mails if m[0] == email] == [] and await _noted(sys_sessions, d.id) is False
    await run_reminders(at(day, 8))
    mine = [m for m in mails if m[0] == email]
    assert len(mine) == 1
    body = mine[0][2]
    assert ENDED in body.splitlines()
    # the account and the project are never named in the line
    assert "Rent: Kofi" not in body and "Flat 4B project" not in body and "secret memo" not in body
    assert await _noted(sys_sessions, d.id) is True
    before = len(mails)
    await run_reminders(at(day + timedelta(days=1), 8))
    assert not any("have ended" in m[2] for m in mails[before:] if m[0] == email)


async def test_ended_note_waits_while_the_morning_email_is_off(env, mails, monkeypatch):
    from datetime import date

    from sqlalchemy import update

    from app.models.debtor import Debtor
    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    own, _acc, email, d = await _ended_rent(client, sys_sessions, monkeypatch)
    assert (await client.put(f"{API}/me/reminders", json={"days_before": 0}, headers=own)).status_code == 200
    day = date(2026, 12, 20)
    await run_reminders(at(day, 8))
    assert [m for m in mails if m[0] == email] == [] and await _noted(sys_sessions, d.id) is False
    # a switched-off setup is never noted, even once the email is back on
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.id == d.id).values(enabled=False))
        await s.commit()
    assert (await client.put(f"{API}/me/reminders", json={"days_before": 3}, headers=own)).status_code == 200
    await run_reminders(at(day + timedelta(days=1), 8))
    assert not any("have ended" in m[2] for m in mails if m[0] == email)
    assert await _noted(sys_sessions, d.id) is False
    # switched on again: the next morning email carries it
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.id == d.id).values(enabled=True))
        await s.commit()
    await run_reminders(at(day + timedelta(days=2), 8))
    assert any(ENDED in m[2].splitlines() for m in mails if m[0] == email)
    assert await _noted(sys_sessions, d.id) is True


# --- fix round 1: the note's household key, who is told, and a stale note -------------------------------

# 13:00 in Kolkata is 07:30 UTC: past the morning for an owner there and for a member on UTC
LATE_MORNING = 13


async def _admin(client, sys_sessions, org, acc=None):
    """A second member (admin, full rights, UTC); with ``acc``, the one who switched that setup on."""
    from sqlalchemy import select, update

    from app.models.debtor import Debtor
    from app.models.household import HouseholdMember
    from app.models.user import AppUser
    from tests.integration.helpers import dev

    handle = f"adm-{uuid.uuid4().hex[:6]}"
    h = auth(dev(handle, org, "admin"))
    assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    async with sys_sessions() as s:
        uid = (await s.execute(select(AppUser.id).where(AppUser.email == f"{handle}@example.com"))).scalar_one()
        await s.execute(update(HouseholdMember).where(HouseholdMember.user_id == uid).values(can_view_shadow=True))
        if acc is not None:
            await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(acc)).values(set_up_by=uid))
        await s.commit()
    return h, f"{handle}@example.com", uid


async def _ended_rent_in(client, sys_sessions, monkeypatch, *, primary=None):
    """Like ``_ended_rent``, with an optional hidden part on the rent line."""
    from sqlalchemy import select, update

    from app.models.debtor import Debtor
    from tests.integration.test_debt_reminders import RENT_DUE, _org, _rent_account, _switch_on

    own, b, email = await _org(client, sys_sessions)
    acc = await _rent_account(client, own, b, primary=primary)
    await _switch_on(client, own, acc, monkeypatch)
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(acc)).values(ended_for=RENT_DUE, ended_noted=False))
        d = (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(acc)))).scalar_one()
        await s.commit()
    return own, acc, email, d, None


def _ended_to(mails, email) -> bool:
    return any(ENDED in m[2].splitlines() for m in mails if m[0] == email)


async def test_ended_note_with_a_hidden_part_after_another_households_cards(env, mails, monkeypatch):
    """The note's amount is worked out under its own household's key, whatever the run did before."""
    from datetime import date

    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    day = date(2026, 12, 20)
    # another organisation whose card payments the run checks first (its key on the shared session)
    _org, _sub, own1, _home, _shop = await _org_with_bill(client)
    await _card(client, own1, due=day + timedelta(days=2))
    _own, _acc, email, d, _ = await _ended_rent_in(client, sys_sessions, monkeypatch, primary="60")
    await run_reminders(at(day, LATE_MORNING))
    assert _ended_to(mails, email)  # the whole amount, hidden part included, to the person who set it up
    assert await _noted(sys_sessions, d.id) is True


async def test_ended_note_goes_to_the_owner_when_the_setter_lost_full_amounts(env, mails, monkeypatch):
    from datetime import date

    from sqlalchemy import update

    from app.core.security import DEV_ROLE_PERMISSIONS
    from app.models.household import HouseholdMember
    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    own, acc, owner_email, d, _ = await _ended_rent_in(client, sys_sessions, monkeypatch)
    _h, admin_email, uid = await _admin(client, sys_sessions, await _org_of(client, own), acc)
    async with sys_sessions() as s:  # full amounts taken away
        perms = [p for p in DEV_ROLE_PERMISSIONS["admin"] if p != "transaction.view_shadow"]
        await s.execute(update(HouseholdMember).where(HouseholdMember.user_id == uid).values(token_permissions=perms))
        await s.commit()
    await run_reminders(at(date(2026, 12, 20), LATE_MORNING))
    assert not any("have ended" in m[2] for m in mails if m[0] == admin_email)
    assert _ended_to(mails, owner_email)
    assert await _noted(sys_sessions, d.id) is True


async def _org_of(client, own) -> uuid.UUID:
    """The org id behind an owner's dev token (``dev:{sub}:{email}:{org}:{role}``)."""
    return uuid.UUID(own["Authorization"].split(":")[3])


async def test_ended_note_goes_to_the_setter_while_they_qualify(env, mails, monkeypatch):
    from datetime import date

    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    own, acc, owner_email, d, _ = await _ended_rent_in(client, sys_sessions, monkeypatch)
    _h, admin_email, _uid = await _admin(client, sys_sessions, await _org_of(client, own), acc)
    await run_reminders(at(date(2026, 12, 20), LATE_MORNING))
    assert _ended_to(mails, admin_email) and not _ended_to(mails, owner_email)
    assert await _noted(sys_sessions, d.id) is True


async def test_ended_note_goes_to_the_owner_when_the_setters_email_is_off(env, mails, monkeypatch):
    from datetime import date

    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    own, acc, owner_email, d, _ = await _ended_rent_in(client, sys_sessions, monkeypatch)
    h, admin_email, _uid = await _admin(client, sys_sessions, await _org_of(client, own), acc)
    assert (await client.put(f"{API}/me/reminders", json={"days_before": 0}, headers=h)).status_code == 200
    await run_reminders(at(date(2026, 12, 20), LATE_MORNING))
    assert not any(m[0] == admin_email for m in mails)
    assert _ended_to(mails, owner_email)
    assert await _noted(sys_sessions, d.id) is True


async def test_ended_note_waits_when_nobody_qualifies(env, mails, monkeypatch):
    from datetime import date

    from tests.integration.test_debt_reminders import at

    client, sys_sessions, _ = env
    own, acc, owner_email, d, _ = await _ended_rent_in(client, sys_sessions, monkeypatch)
    h, admin_email, _uid = await _admin(client, sys_sessions, await _org_of(client, own), acc)
    for who in (h, own):
        assert (await client.put(f"{API}/me/reminders", json={"days_before": 0}, headers=who)).status_code == 200
    await run_reminders(at(date(2026, 12, 20), LATE_MORNING))
    assert not any(m[0] in (admin_email, owner_email) for m in mails)
    assert await _noted(sys_sessions, d.id) is False


async def test_stale_ended_note_is_dropped(env, mails, monkeypatch):
    """The ended charge was paid and reminders restarted for a newer one, or nothing is owed any more:
    no note, and it is marked done."""
    from datetime import date

    from sqlalchemy import update

    from app.models.debtor import Debtor
    from tests.integration.test_debt_reminders import RENT_DUE, _pay, at

    client, sys_sessions, _ = env
    _own, _acc, email, d, _ = await _ended_rent_in(client, sys_sessions, monkeypatch)
    async with sys_sessions() as s:  # Final's limit was reached for an older charge, since paid
        await s.execute(update(Debtor).where(Debtor.id == d.id).values(ended_for=RENT_DUE - timedelta(days=30)))
        await s.commit()
    day = date(2026, 12, 20)
    await run_reminders(at(day, 8))
    assert not any("have ended" in m[2] for m in mails if m[0] == email)
    assert await _noted(sys_sessions, d.id) is True

    own2, acc2, email2, d2, _ = await _ended_rent_in(client, sys_sessions, monkeypatch)
    from tests.integration.helpers import book

    b = await book(client, own2, name="Pay book")
    await _pay(client, own2, b, acc2)  # all paid
    await run_reminders(at(day, 8))
    assert not any("have ended" in m[2] for m in mails if m[0] == email2)
    assert await _noted(sys_sessions, d2.id) is True
