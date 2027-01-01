"""A backup restores into a new, empty organization with the same books; it never overwrites real data.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import json
import uuid
from datetime import date

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

OWNER = ["project.manage", "transaction.create", "account.manage", "report.view", "member.manage",
         "budget.manage", "transaction.view_shadow", "instrument.manage", "vault.read", "vault.manage"]


async def _owner(client, currency="INR"):
    org = uuid.uuid4()
    h = auth(signed(f"bk-{uuid.uuid4().hex[:6]}", org_id=org, org_role="owner", permissions=OWNER))
    if currency:
        await set_org_currency(client, h, currency)
    else:
        await client.get(f"{API}/me", headers=h)
    return org, h


async def _books(client, h):
    home = (await client.post(f"{API}/projects", json={"name": "Home"}, headers=h)).json()["id"]
    codes = {a["code"]: a["id"] for a in (await client.get(f"{API}/accounts", headers=h)).json()}
    bank = (await client.post(f"{API}/accounts", headers=h, json={
        "name": "Savings", "parent_account_id": codes["1120"], "opening_balance": "1000", "opening_project_id": home})).json()
    for amount in ("120", "80"):
        r = await client.post(f"{API}/transactions", headers=h, json={
            "project_id": home, "date": date(2026, 11, 3).isoformat(), "currency": "INR", "status": "posted",
            "description": "Groceries", "lines": [
                {"account_id": codes["5300"], "direction": "debit", "amount": amount},
                {"account_id": bank["id"], "direction": "credit", "amount": amount}]})
        assert r.status_code == 201, r.text
    r = await client.post(f"{API}/recurring", headers=h, json={
        "name": "Rent", "project_id": home, "currency": "INR", "kind": "rent", "frequency": "monthly",
        "start_date": "2027-01-01", "lines": [
            {"account_id": codes["5100"], "direction": "debit", "amount": "500"},
            {"account_id": bank["id"], "direction": "credit", "amount": "500"}]})
    assert r.status_code == 201, r.text
    await client.post(f"{API}/budgets", headers=h, json={"project_id": home, "name": "Monthly", "period": "2026-11", "limit_amount": "900"})
    await client.post(f"{API}/goals", headers=h, json={"name": "Buffer", "target_amount": "5000", "currency": "INR", "account_id": bank["id"]})
    await client.post(f"{API}/vaults", headers=h, json={"name": "Bank login", "value": "never-in-backups"})
    return home, bank


async def test_backup_restores_into_an_empty_organization(env):
    client, _, _ = env
    _org, a = await _owner(client)
    await _books(client, a)
    backup = await client.get(f"{API}/export/data", headers=a)
    assert backup.status_code == 200 and "never-in-backups" not in backup.text

    _org2, b = await _owner(client, currency=None)  # brand new, not even set up
    assert (await client.get(f"{API}/restore/possible", headers=b)).json() == {"possible": True}
    r = await client.post(f"{API}/restore", headers=b, files={"file": ("backup.json", backup.content, "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["restored"]["transaction"] == 3  # two entries and the opening balance

    # same books on the other side
    assert [p["name"] for p in (await client.get(f"{API}/projects", headers=b)).json()] == ["Home"]
    txns = (await client.get(f"{API}/transactions", headers=b)).json()
    a_txns = (await client.get(f"{API}/transactions", headers=a)).json()
    shape = lambda ts: sorted((t["date"], t.get("description") or "", t["status"]) for t in ts)  # noqa: E731
    assert shape(txns) == shape(a_txns)
    rec = (await client.get(f"{API}/recurring", headers=b)).json()
    b_accounts = {x["id"] for x in (await client.get(f"{API}/accounts", headers=b)).json()}
    assert len(rec) == 1 and all(ln["account_id"] in b_accounts for ln in rec[0]["lines"])  # links point at new rows
    settings = (await client.get(f"{API}/households/current/settings", headers=b)).json()
    assert settings["base_currency"] == "INR"
    assert (await client.get(f"{API}/restore/possible", headers=b)).json() == {"possible": False}


async def test_restore_refuses_an_organization_with_data_or_a_bad_file(env):
    client, _, _ = env
    _org, a = await _owner(client)
    await _books(client, a)
    backup = (await client.get(f"{API}/export/data", headers=a)).content
    r = await client.post(f"{API}/restore", headers=a, files={"file": ("b.json", backup, "application/json")})
    assert r.status_code == 400 and "empty" in r.json()["detail"]
    _org2, b = await _owner(client, currency=None)
    bad = await client.post(f"{API}/restore", headers=b, files={"file": ("b.json", json.dumps({"x": 1}).encode(), "application/json")})
    assert bad.status_code == 400 and "not a CountPanda backup" in bad.json()["detail"]


async def test_only_the_owner_restores(env):
    client, _, _ = env
    org, a = await _owner(client)
    backup = (await client.get(f"{API}/export/data", headers=a)).content
    admin = auth(signed(f"ad-{uuid.uuid4().hex[:6]}", org_id=org, org_role="admin", permissions=OWNER))
    r = await client.post(f"{API}/restore", headers=admin, files={"file": ("b.json", backup, "application/json")})
    assert r.status_code == 403


async def test_lending_contacts_and_history_round_trip(env, monkeypatch, tmp_path):
    from datetime import UTC, datetime

    from sqlalchemy import select, update

    from app.api.v1 import lendings as lendings_api
    from app.models.debtor import Debtor
    from app.models.lending import Lending, LendingReminder
    from tests.integration.helpers import book, make_org
    from tests.integration.test_lending_documents import PDF, _file
    from tests.integration.test_lendings import _lend

    monkeypatch.setattr(lendings_api.att.settings, "attachment_dir", str(tmp_path))
    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    who = f"Ravi-{uuid.uuid4().hex[:6]}"
    ln = await _lend(client, own, b, person=who, due_on="2027-06-01")
    lid = ln["id"]
    r = await client.patch(f"{API}/lendings/{lid}", headers=own, json={
        "contact_phone": "+442079460958", "contact_email": "ravi@example.com", "reminder_mode": "auto"})
    assert r.status_code == 200, r.text
    stamp = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)
    async with sys_sessions() as s:
        await s.execute(update(Debtor).where(Debtor.account_id == uuid.UUID(ln["account_id"])).values(
            stops={"ravi@example.com": stamp.isoformat(), "old@example.com": stamp.isoformat()},
            whatsapp_consent_at=stamp, link_version=2))
        hh = (await s.execute(select(Lending.household_id).where(Lending.id == uuid.UUID(lid)))).scalar_one()
        s.add(LendingReminder(household_id=hh, lending_id=uuid.UUID(lid), channel="email", how="auto", stage="due",
                              overdue_number=None, status="sent", for_due_on=date(2027, 6, 1), created_at=stamp))
        await s.commit()
    r = await client.post(f"{API}/lendings/{lid}/reminders/prepared", json={"channel": "email"}, headers=own)
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/lendings/{lid}/documents", files=_file("IOU.pdf"), headers=own)
    assert r.status_code == 201, r.text

    backup = (await client.get(f"{API}/export/data", headers=own)).content
    assert json.loads(backup)["tables"]["lending_reminder"] and "lending_document" not in json.loads(backup)["tables"]

    async def restore_into_fresh(content):
        o2, _ = await make_org(client, currency=None)
        r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", content, "application/json")})
        assert r.status_code == 200, r.text
        async with sys_sessions() as s:
            rows = list((await s.execute(select(Lending).where(Lending.person == who, Lending.id != uuid.UUID(lid)))).scalars())
            assert len(rows) == 1
            rems = list((await s.execute(select(LendingReminder).where(LendingReminder.lending_id == rows[0].id))).scalars())
        return o2, rows[0], rems

    async def setup_of(loan):
        async with sys_sessions() as s:
            return (await s.execute(select(Debtor).where(Debtor.account_id == loan.account_id))).scalar_one_or_none()

    o2, new, rems = await restore_into_fresh(backup)
    d = await setup_of(new)
    # contacts, the agreement, the stops and the link version come back; the setup comes back switched off
    assert (d.phone, d.email, d.name) == ("+442079460958", "ravi@example.com", who)
    assert d.whatsapp_consent_at == stamp and d.link_version == 2
    assert set(d.stops) == {"ravi@example.com", "old@example.com"}
    assert d.enabled is False and d.set_up_by is None and d.household_id == new.household_id
    assert new.reminder_mode == "manual"
    assert sorted((r.channel, r.how, r.status) for r in rems) == [("email", "auto", "sent"), ("email", "manual", "prepared")]
    auto = next(r for r in rems if r.how == "auto")
    assert (auto.stage, auto.for_due_on, auto.created_at) == ("due", date(2027, 6, 1), stamp)
    assert all(r.household_id == new.household_id for r in rems)
    got = (await client.get(f"{API}/lendings/{new.id}", headers=o2)).json()
    assert got["documents"] == [] and len(got["reminders"]) == 2 and got["stopped"] is True
    assert got["reminder_mode"] == "manual"

    # a backup from before the reminder setups (0042) carries the contacts on the lending row:
    # they become the loan account's setup, switched off
    before = json.loads(backup)
    before["tables"].pop("debtor")
    for row in before["tables"]["lending"]:
        row |= {"contact_phone": "+442079460958", "contact_email": "ravi@example.com", "reminder_mode": "auto",
                "borrower_link_version": 2, "whatsapp_consent_at": stamp.isoformat(),
                "stops": {"ravi@example.com": stamp.isoformat()}}
    o4, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o4, files={"file": ("b.json", json.dumps(before).encode(), "application/json")})
    assert r.status_code == 200, r.text
    async with sys_sessions() as s:
        (pre,) = (await s.execute(select(Lending).where(Lending.person == who, Lending.id.notin_([uuid.UUID(lid), new.id])))).scalars().all()
    d = await setup_of(pre)
    assert (d.phone, d.email, d.link_version, d.whatsapp_consent_at) == ("+442079460958", "ravi@example.com", 2, stamp)
    assert set(d.stops) == {"ravi@example.com"} and d.enabled is False and d.set_up_by is None
    assert pre.reminder_mode == "manual"

    # an old backup, from before contacts, the setups and the reminder table existed, still restores with the defaults
    old = json.loads(backup)
    old["tables"].pop("lending_reminder")
    old["tables"].pop("debtor")
    for row in old["tables"]["lending"]:
        row.pop("reminder_mode")
    # the restored copies so far are the ones to tell apart: leave them out of the query by id
    first = [new.id, pre.id]

    o3, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o3, files={"file": ("b.json", json.dumps(old).encode(), "application/json")})
    assert r.status_code == 200, r.text
    async with sys_sessions() as s:
        rows = list((await s.execute(select(Lending).where(Lending.person == who, Lending.id.notin_([uuid.UUID(lid), *first])))).scalars())
        assert len(rows) == 1
        n = rows[0]
        assert n.reminder_mode == "manual"
        assert (await s.execute(select(Debtor).where(Debtor.account_id == n.account_id))).first() is None
        assert (await s.execute(select(LendingReminder).where(LendingReminder.lending_id == n.id))).first() is None


async def test_backups_from_before_the_list_of_stops_restore_their_stop(env):
    """Backups from before 0028 carry one stop: ``stopped_at`` with ``stopped_email`` (0026-0027), or
    ``stopped_at`` alone (before 0026, under the loan's contact email). Each restores as a stop."""
    from sqlalchemy import select

    from app.models.lending import Lending
    from tests.integration.helpers import book, make_org
    from tests.integration.test_lendings import _lend

    client, sys_sessions, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    who = f"Old-{uuid.uuid4().hex[:6]}"
    ln = await _lend(client, own, b, person=who, contact_email="ravi@example.com")
    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    # files that old kept the contact on the lending row and had no reminder setups
    data["tables"].pop("debtor")
    seen = {uuid.UUID(ln["id"])}
    for old in ({"stopped_email": "ravi@example.com"}, {}):
        for row in data["tables"]["lending"]:
            row.pop("stops", None)
            row.pop("stopped_email", None)
            row |= {"contact_email": "ravi@example.com", "stopped_at": "2026-12-01T00:00:00+00:00", **old}
        o2, _ = await make_org(client, currency=None)
        r = await client.post(f"{API}/restore", headers=o2,
                              files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
        assert r.status_code == 200, r.text
        async with sys_sessions() as s:
            rows = (await s.execute(select(Lending).where(Lending.person == who))).scalars().all()
        (n,) = [x for x in rows if x.id not in seen]
        seen.add(n.id)
        got = (await client.get(f"{API}/lendings/{n.id}", headers=o2)).json()
        assert got["stopped"] is True and got["stopped_on"] == "2026-12-01", old


async def _split_books(client, sys_sessions):
    from tests.integration.test_hidden_at_rest_storage import split_book

    h, b = await split_book(client, sys_sessions, currency="INR")
    split = {"split_mode": "percent", "split_percent": "70"}
    r = await client.post(f"{API}/transactions", headers=h, json={
        "project_id": b["project"], "date": "2026-11-03", "currency": "INR", "status": "posted",
        "description": "Split entry", "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "100", **split},
            {"account_id": b["cash"], "direction": "credit", "amount": "100", **split}]})
    assert r.status_code == 201, r.text
    return h


async def _restored_split_figures(client, h) -> list[tuple]:
    from decimal import Decimal

    txns = (await client.get(f"{API}/transactions", headers=h)).json()
    [t] = [t for t in txns if t.get("description") == "Split entry"]
    return [(Decimal(str(ln["amount"])), Decimal(str(ln["primary_amount"])), Decimal(str(ln["shadow_amount"])),
             ln["split_mode"]) for ln in t["lines"]]


async def _restore(client, content) -> tuple[dict, object]:
    from tests.integration.helpers import make_org

    o2, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", content, "application/json")})
    return o2, r


async def test_split_lines_survive_backup_and_restore(env):
    from decimal import Decimal

    client, sys_sessions, _ = env
    own = await _split_books(client, sys_sessions)
    raw = (await client.get(f"{API}/export/data", headers=own)).content
    data = json.loads(raw)
    assert data["format"] == "worthwise-backup-2"
    lines = data["tables"]["transaction_line"]
    assert len(lines) == 2 and b"hidden_enc" not in raw and b"enc1:" not in raw
    for ln in lines:
        assert ln["shadow_amount"] == "30.0000" and ln["amount"] == "100.0000" and ln["primary_amount"] == "70.0000"

    o2, r = await _restore(client, raw)
    assert r.status_code == 200, r.text
    want = [(Decimal("100"), Decimal("70"), Decimal("30"), "percent")] * 2
    assert await _restored_split_figures(client, o2) == want


async def test_restore_old_file_with_split_lines(env):
    """A file written before the hidden part was encrypted (the same fields, by hand) restores the same way."""
    from decimal import Decimal

    client, sys_sessions, _ = env
    own = await _split_books(client, sys_sessions)
    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    for ln in data["tables"]["transaction_line"]:  # an old file wrote the numbers, unquoted or quoted
        ln["amount"], ln["primary_amount"], ln["shadow_amount"] = "100", "70", "30.0000"
    o2, r = await _restore(client, json.dumps(data).encode())
    assert r.status_code == 200, r.text
    assert await _restored_split_figures(client, o2) == [(Decimal("100"), Decimal("70"), Decimal("30"), "percent")] * 2

    # a file without shadow_amount at all reads as nothing hidden
    for ln in data["tables"]["transaction_line"]:
        ln.pop("shadow_amount")
        ln["amount"] = ln["primary_amount"] = "100"
        ln["split_mode"] = "none"
    o3, r = await _restore(client, json.dumps(data).encode())
    assert r.status_code == 200, r.text
    assert await _restored_split_figures(client, o3) == [(Decimal("100"), Decimal("100"), Decimal("0"), "none")] * 2


async def test_restore_refuses_lines_that_dont_add_up(env):
    client, sys_sessions, _ = env
    own = await _split_books(client, sys_sessions)
    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    data["tables"]["transaction_line"][0]["amount"] = "123.4567"
    o2, r = await _restore(client, json.dumps(data).encode())
    assert r.status_code == 400, r.text
    detail = r.json()["detail"]
    assert "don't add up" in detail
    assert not any(ch.isdigit() for ch in detail)
    assert (await client.get(f"{API}/restore/possible", headers=o2)).json() == {"possible": True}


async def _todo_books(client, h, home):
    mine = (await client.post(f"{API}/todo-folders", json={"name": "Personal plans"}, headers=h)).json()["id"]
    r = await client.post(f"{API}/todos", json={"title": "Visit Sharmistha Masi", "folder_id": mine}, headers=h)
    assert r.status_code == 201, r.text
    fam = (await client.post(f"{API}/todo-folders", json={"name": "Family jobs", "project_id": home}, headers=h)).json()["id"]
    me = (await client.get(f"{API}/me", headers=h)).json()["id"]
    r = await client.post(f"{API}/todos", json={"title": "Renew FD", "folder_id": fam, "assignee_id": me, "notes": "SBI branch"}, headers=h)
    assert r.status_code == 201, r.text


async def test_backup_has_shared_todos_but_never_only_me(env):
    client, _, _ = env
    _org, a = await _owner(client)
    home, _bank = await _books(client, a)
    await _todo_books(client, a, home)
    backup = await client.get(f"{API}/export/data", headers=a)
    assert backup.status_code == 200
    assert "Renew FD" in backup.text and "Family jobs" in backup.text
    assert "Sharmistha" not in backup.text and "Personal plans" not in backup.text and "My to-dos" not in backup.text


async def test_restore_brings_back_shared_todos(env):
    client, _, _ = env
    _org, a = await _owner(client)
    home, _bank = await _books(client, a)
    await _todo_books(client, a, home)
    backup = await client.get(f"{API}/export/data", headers=a)
    _org2, b = await _owner(client, currency=None)
    r = await client.post(f"{API}/restore", headers=b, files={"file": ("backup.json", backup.content, "application/json")})
    assert r.status_code == 200, r.text
    folders = {f["name"]: f for f in (await client.get(f"{API}/todo-folders", headers=b)).json()}
    projects = {p["name"]: p["id"] for p in (await client.get(f"{API}/projects", headers=b)).json()}
    fam = folders["Family jobs"]
    assert fam["project_id"] == projects["Home"] and fam["mine"] is True
    [t] = (await client.get(f"{API}/todos", params={"folder_id": fam["id"]}, headers=b)).json()
    assert (t["title"], t["notes"], t["assignee_id"]) == ("Renew FD", "SBI branch", None)
    assert "Personal plans" not in folders


async def test_restore_keeps_two_shared_folders_with_the_same_name(env):
    client, _, _ = env
    org, a = await _owner(client)
    home, _bank = await _books(client, a)
    wife = auth(signed(f"bkw-{uuid.uuid4().hex[:6]}", org_id=org, org_role="admin", permissions=OWNER))
    for h in (a, wife):
        r = await client.post(f"{API}/todo-folders", json={"name": "Family", "project_id": home}, headers=h)
        assert r.status_code == 201, r.text
    backup = await client.get(f"{API}/export/data", headers=a)
    _org2, b = await _owner(client, currency=None)
    r = await client.post(f"{API}/restore", headers=b, files={"file": ("backup.json", backup.content, "application/json")})
    assert r.status_code == 200, r.text
    names = sorted(f["name"] for f in (await client.get(f"{API}/todo-folders", headers=b)).json())
    assert names == ["Family", "Family 2", "My to-dos"]


async def test_saved_plans_survive_backup_and_restore(env):
    client, _, _ = env
    _org, a = await _owner(client)
    home, _bank = await _books(client, a)
    now = date.today().strftime("%Y-%m")
    following = date(date.today().year + (date.today().month // 12), date.today().month % 12 + 1, 1).strftime("%Y-%m")
    a_codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=a)).json()}
    assert (await client.get(f"{API}/plans/{home}", params={"period": now}, headers=a)).status_code == 200
    r = await client.put(f"{API}/plans/{home}/lines/{a_codes['5300']}", json={"period": now, "amount": "777"}, headers=a)
    assert r.status_code == 200, r.text
    before = {x["account_id"]: x for x in r.json()["rows"]}[a_codes["5300"]]

    backup = await client.get(f"{API}/export/data", headers=a)
    _org2, b = await _owner(client, currency=None)
    assert (await client.post(f"{API}/restore", headers=b, files={"file": ("backup.json", backup.content, "application/json")})).status_code == 200

    b_home = (await client.get(f"{API}/projects", headers=b)).json()[0]["id"]
    b_codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=b)).json()}
    plan = (await client.get(f"{API}/plans/{b_home}", params={"period": now}, headers=b)).json()
    after = {x["account_id"]: x for x in plan["rows"]}[b_codes["5300"]]
    assert (after["original"], after["projected"], after["edited"]) == (before["original"], before["projected"], True)
    later = (await client.get(f"{API}/plans/{b_home}", params={"period": following}, headers=b)).json()
    assert float({x["account_id"]: x for x in later["rows"]}[b_codes["5300"]]["projected"]) == 777


async def test_advance_pair_survives_backup_and_restore(env):
    client, _, _ = env
    _org, a = await _owner(client)
    home, bank = await _books(client, a)
    a_codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=a)).json()}
    today = date.today()
    nxt = date(today.year + (today.month // 12), today.month % 12 + 1, 1)
    body = {"project_id": home, "date": today.isoformat(), "currency": "INR", "status": "posted", "description": "LLA",
            "advance_month": nxt.isoformat(),
            "lines": [{"account_id": bank["id"], "direction": "debit", "amount": "500"},
                      {"account_id": a_codes["4100"], "direction": "credit", "amount": "500"}]}
    r = await client.post(f"{API}/transactions", json=body, headers=a)
    assert r.status_code == 201, r.text

    backup = await client.get(f"{API}/export/data", headers=a)
    _org2, b = await _owner(client, currency=None)
    assert (await client.post(f"{API}/restore", headers=b, files={"file": ("backup.json", backup.content, "application/json")})).status_code == 200
    listed = (await client.get(f"{API}/transactions", headers=b)).json()
    orig = next(t for t in listed if t["advance_month"])
    clearing = next(t for t in listed if t["advance_of_id"])
    assert clearing["advance_of_id"] == orig["id"] and orig["advance_entry_id"] == clearing["id"]
    assert clearing["date"] == nxt.isoformat()


async def test_restore_drops_receipt_details_from_the_file(env, monkeypatch, tmp_path):
    """A backup file is user-editable: a receipt's stored path and type must never come from it."""
    import json

    from app.core.config import settings

    monkeypatch.setattr(settings, "attachment_dir", str(tmp_path))
    client, _, _ = env
    _org, a = await _owner(client)
    await _books(client, a)
    data = json.loads((await client.get(f"{API}/export/data", headers=a)).content)
    rows = data["tables"]["transaction"]
    rows[0].update(attachment_url=f"{uuid.uuid4()}/x.pdf", attachment_name="x.html", attachment_type="text/html")
    o2, r = await _restore(client, json.dumps(data).encode())
    assert r.status_code == 200, r.text
    listed = (await client.get(f"{API}/transactions", headers=o2)).json()
    items = listed["items"] if isinstance(listed, dict) else listed
    assert items and not any(t.get("has_attachment") for t in items)


async def _old_loan_reminder(sys_sessions, lid: str, when) -> None:
    """A due-day reminder the old loan sender sent (its rows are kept as history; new ones are
    debt_reminder rows, which the backup takes from Task 7 on)."""
    from sqlalchemy import select

    from app.models.lending import Lending
    from app.models.notification import Notification
    from app.services import lending_reminders as lr
    from tests.integration.test_lending_schedule import DUE

    loan = uuid.UUID(lid)
    async with sys_sessions() as s:
        hh = (await s.execute(select(Lending.household_id).where(Lending.id == loan))).scalar_one()
        s.add(Notification(household_id=hh, kind=lr.KIND, subject_id=loan, channel="email",
                           to_address="ravi@example.com", dedupe_key=lr.dedupe_key(loan, DUE, "due", None, "email"),
                           for_date=DUE, stage="due", send_at=when, sent_at=when, status="sent", attempts=1))
        await s.commit()


async def test_backup_keeps_money_lent_history_and_no_other_alerts(env, monkeypatch):
    from sqlalchemy import select

    from app.models.lending import Lending, LendingReminder
    from app.models.notification import Notification
    from app.services import lending_reminders as lr
    from app.services import mailer
    from tests.integration.helpers import make_org
    from tests.integration.test_lending_schedule import DUE, _auto_loan, at

    async def deliver(*a, **k):
        return None

    monkeypatch.setattr(mailer, "deliver", deliver)
    client, sys_sessions, _ = env
    who = f"Ravi-{uuid.uuid4().hex[:6]}"
    own, _, ln, _ = await _auto_loan(client, sys_sessions, person=who)
    await _old_loan_reminder(sys_sessions, ln["id"], at(DUE, 9, 30))
    async with sys_sessions() as s:
        hh, uid = (await s.execute(select(Lending.household_id, Lending.created_by).where(Lending.id == uuid.UUID(ln["id"])))).one()
        s.add(Notification(household_id=hh, kind="todo_due", subject_id=uuid.uuid4(), channel="email", user_id=uid,
                           to_address="me@example.com", dedupe_key=f"todo_due:{uuid.uuid4()}", send_at=at(DUE, 9),
                           status="sent", attempts=1))
        await s.commit()

    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    rows = data["tables"]["notification"]
    assert [(r["kind"], r["status"], r["stage"]) for r in rows] == [(lr.KIND, "sent", "due")]
    assert rows[0]["user_id"] is None and rows[0]["to_address"] is None

    o2, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 200, r.text
    async with sys_sessions() as s:
        new = (await s.execute(select(Lending).where(Lending.person == who, Lending.id != uuid.UUID(ln["id"])))).scalar_one()
        got = list((await s.execute(select(Notification).where(Notification.household_id == new.household_id))).scalars())
        assert (await s.execute(select(LendingReminder).where(LendingReminder.lending_id == new.id))).first() is None
    assert [(n.kind, n.subject_id, n.status, n.user_id, n.to_address) for n in got] == [(lr.KIND, new.id, "sent", None, None)]
    assert got[0].dedupe_key == lr.dedupe_key(new.id, DUE, "due", None, "email")


async def test_backup_keeps_unconfirmed_sends_and_no_error_text(env, monkeypatch):
    """Final review #3/#4: a reminder whose send was not confirmed is kept as sent (so it never goes twice
    after a restore), and an old backup's error text, which could quote an address, is not copied."""
    from sqlalchemy import select, update

    from app.models.lending import Lending
    from app.models.notification import Notification
    from app.services import lending_reminders as lr
    from app.services import mailer
    from tests.integration.helpers import make_org
    from tests.integration.test_lending_schedule import DUE, _auto_loan, at

    async def deliver(*a, **k):
        return None

    monkeypatch.setattr(mailer, "deliver", deliver)
    client, sys_sessions, _ = env
    who = f"Ravi-{uuid.uuid4().hex[:6]}"
    own, _, ln, _ = await _auto_loan(client, sys_sessions, person=who)
    await _old_loan_reminder(sys_sessions, ln["id"], at(DUE, 9, 30))
    async with sys_sessions() as s:
        await s.execute(update(Notification).where(Notification.subject_id == uuid.UUID(ln["id"])).values(status="sending"))
        await s.commit()

    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    assert [(r["stage"], r["status"]) for r in data["tables"]["notification"]] == [("due", "sent")]
    loan = next(x for x in data["tables"]["lending"] if x["id"] == ln["id"])
    data["tables"]["lending_reminder"].append({  # as an old backup held an automatic reminder
        "id": str(uuid.uuid4()), "household_id": loan["household_id"], "lending_id": ln["id"], "channel": "email",
        "how": "auto", "stage": "before", "overdue_number": None, "status": "failed",
        "error": "550 ravi@example.com refused", "for_due_on": DUE.isoformat(), "created_at": "2026-12-17T04:00:00+00:00",
    })

    o2, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 200, r.text
    async with sys_sessions() as s:
        new = (await s.execute(select(Lending).where(Lending.person == who, Lending.id != uuid.UUID(ln["id"])))).scalar_one()
        got = list((await s.execute(select(Notification).where(Notification.household_id == new.household_id)
                                    .order_by(Notification.stage))).scalars())
    assert [(n.stage, n.status, n.last_error) for n in got] == [("before", "failed", None), ("due", "sent", None)]
    assert got[1].dedupe_key == lr.dedupe_key(new.id, DUE, "due", None, "email")


# --- reminders to people who owe you: setups, levels and history ---------------------------------------


async def _rent_setup(client, sys_sessions, monkeypatch, name: str):
    """A tenant's account (named ``name``) with its setup switched on, hold on, and the levels saved."""
    from tests.integration.test_debt_reminders import _org, _rent_account, _switch_on
    from tests.integration.test_debt_settings import _levels

    own, b, _email = await _org(client, sys_sessions)
    acc = await _rent_account(client, own, b, name)
    await _switch_on(client, own, acc, monkeypatch, hold=True, phone="+442079460958")
    body = {"heads_up": False, "levels": _levels(l2={"start_days": 20, "subject": "Rent is late", "body": "Hi {name}"})}
    r = await client.put(f"{API}/debt-reminders/settings", headers=own, json=body)
    assert r.status_code == 200, r.text
    return own, acc


async def _restore_file(client, data: dict):
    from tests.integration.helpers import make_org

    o2, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 200, r.text
    return o2


async def _restored_account(sys_sessions, name: str, old: str):
    from sqlalchemy import select

    from app.models.account import Account

    async with sys_sessions() as s:
        return (await s.execute(select(Account).where(Account.name == name, Account.id != uuid.UUID(old)))).scalar_one()


async def test_backup_keeps_setups_switched_off_on_restore(env, monkeypatch):
    from sqlalchemy import select

    from app.models.debtor import Debtor, DebtReminderSettings

    client, sys_sessions, _ = env
    name = f"Rent: Kofi {uuid.uuid4().hex[:6]}"
    own, acc = await _rent_setup(client, sys_sessions, monkeypatch, name)
    async with sys_sessions() as s:
        old = (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(acc)))).scalar_one()
    assert old.enabled is True and old.set_up_by is not None and old.hold_level is not None

    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    assert [r["account_id"] for r in data["tables"]["debtor"]] == [acc]
    (saved,) = data["tables"]["debt_reminder_settings"]
    assert saved["heads_up"] is False and saved["levels"][2]["subject"] == "Rent is late"

    o2 = await _restore_file(client, data)
    new_acc = await _restored_account(sys_sessions, name, acc)
    async with sys_sessions() as s:
        d = (await s.execute(select(Debtor).where(Debtor.account_id == new_acc.id))).scalar_one()
        st = (await s.execute(select(DebtReminderSettings).where(DebtReminderSettings.household_id == new_acc.household_id))).scalar_one()
    assert d.enabled is False and d.set_up_by is None and d.id != old.id
    assert d.household_id == new_acc.household_id
    assert (d.name, d.email, d.phone, d.term_days, d.hold_level) == (old.name, old.email, old.phone, old.term_days, old.hold_level)
    assert st.heads_up is False and st.levels[2]["subject"] == "Rent is late" and st.levels[2]["start_days"] == 20
    got = (await client.get(f"{API}/debt-reminders/settings", headers=o2)).json()
    assert got["saved"] is True and got["levels"][2]["body"] == "Hi {name}"

    # levels that the settings screen would refuse are refused in a file too
    bad = json.loads(json.dumps(data))
    bad["tables"]["debt_reminder_settings"][0]["levels"][1]["every_days"] = 0
    from tests.integration.helpers import make_org

    o3, _ = await make_org(client, currency=None)
    r = await client.post(f"{API}/restore", headers=o3, files={"file": ("b.json", json.dumps(bad).encode(), "application/json")})
    assert r.status_code == 400, r.text


async def test_restore_replaces_levels_saved_in_the_new_organisation(env, monkeypatch):
    from tests.integration.helpers import make_org
    from tests.integration.test_debt_settings import _levels

    client, sys_sessions, _ = env
    own, _acc = await _rent_setup(client, sys_sessions, monkeypatch, f"Rent: Kofi {uuid.uuid4().hex[:6]}")
    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)

    # the new organisation saved its own levels before restoring: it is still empty
    o2, _ = await make_org(client, currency=None)
    body = {"heads_up": True, "levels": _levels(l2={"start_days": 25, "subject": "Mine", "body": "Hello {name}"})}
    r = await client.put(f"{API}/debt-reminders/settings", headers=o2, json=body)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/restore/possible", headers=o2)).json() == {"possible": True}

    r = await client.post(f"{API}/restore", headers=o2, files={"file": ("b.json", json.dumps(data).encode(), "application/json")})
    assert r.status_code == 200, r.text
    got = (await client.get(f"{API}/debt-reminders/settings", headers=o2)).json()
    assert got["heads_up"] is False
    assert got["levels"][2]["subject"] == "Rent is late" and got["levels"][2]["start_days"] == 20


async def test_backup_keeps_debt_reminder_history_without_addresses(env, monkeypatch):
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.models.debtor import Debtor
    from app.models.notification import Notification
    from app.services import debt_reminders as dr
    from tests.integration.test_debt_reminders import RENT_DUE

    client, sys_sessions, _ = env
    name = f"Rent: Kofi {uuid.uuid4().hex[:6]}"
    own, acc = await _rent_setup(client, sys_sessions, monkeypatch, name)
    when = datetime(2026, 11, 7, 4, tzinfo=UTC)
    async with sys_sessions() as s:
        d = (await s.execute(select(Debtor).where(Debtor.account_id == uuid.UUID(acc)))).scalar_one()

        def row(level, n, status, channel="email", suffix=""):
            return Notification(household_id=d.household_id, kind=dr.KIND, subject_id=d.id, channel=channel,
                                user_id=d.set_up_by, to_address="kofi@example.com",
                                dedupe_key=dr.dedupe_key(d.id, RENT_DUE, level, n, channel) + suffix, for_date=RENT_DUE,
                                stage=str(level), stage_number=n, send_at=when, status=status, attempts=1,
                                last_error="550 kofi@example.com refused" if status == "failed" else None,
                                sent_at=when if status == "sent" else None)

        failed = row(1, 1, "failed")
        s.add(failed)
        await s.flush()
        failed.dedupe_key += f":{failed.id}"  # freed for a later day's try, which went
        s.add_all([row(1, 1, "sent"), row(1, 2, "sending"), row(1, 3, "failed", "whatsapp"),
                   row(1, 4, "queued"), row(1, 5, "cancelled")])
        await s.commit()

    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    rows = [r for r in data["tables"]["notification"] if r["kind"] == dr.KIND]
    assert sorted((r["stage_number"], r["channel"], r["status"]) for r in rows) == [
        (1, "email", "failed"), (1, "email", "sent"), (2, "email", "sent"), (3, "whatsapp", "failed")]
    assert all(r["user_id"] is None and r["to_address"] is None and r["last_error"] is None for r in rows)
    assert "kofi@example.com refused" not in json.dumps(data["tables"]["notification"])

    await _restore_file(client, data)
    new_acc = await _restored_account(sys_sessions, name, acc)
    async with sys_sessions() as s:
        nd = (await s.execute(select(Debtor).where(Debtor.account_id == new_acc.id))).scalar_one()
        got = list((await s.execute(select(Notification).where(Notification.household_id == nd.household_id)
                                    .order_by(Notification.stage_number, Notification.channel))).scalars())
    assert [(n.kind, n.subject_id, n.stage, n.stage_number, n.channel, n.status) for n in got] == [
        (dr.KIND, nd.id, "1", 1, "email", "sent"),  # the failed try and the sent retry share a key: the send is kept
        (dr.KIND, nd.id, "1", 2, "email", "sent"),
        (dr.KIND, nd.id, "1", 3, "whatsapp", "failed"),
    ]
    assert [n.dedupe_key for n in got] == [dr.dedupe_key(nd.id, RENT_DUE, 1, n, c) for n, c in ((1, "email"), (2, "email"), (3, "whatsapp"))]
    assert all(n.user_id is None and n.to_address is None and n.last_error is None for n in got)


async def test_backup_never_holds_inapp_rows(env, monkeypatch):
    from sqlalchemy import select

    from app.models.lending import Lending
    from app.models.notification import Notification
    from app.services import lending_reminders as lr
    from app.services import mailer
    from tests.integration.test_lending_schedule import DUE, _auto_loan, at

    async def deliver(*a, **k):
        return None

    monkeypatch.setattr(mailer, "deliver", deliver)
    client, sys_sessions, _ = env
    own, _, ln, _ = await _auto_loan(client, sys_sessions, person=f"Ravi-{uuid.uuid4().hex[:6]}")
    async with sys_sessions() as s:
        hh, uid = (await s.execute(select(Lending.household_id, Lending.created_by).where(Lending.id == uuid.UUID(ln["id"])))).one()
        s.add(Notification(household_id=hh, kind=lr.KIND, subject_id=uuid.UUID(ln["id"]), channel="inapp", user_id=uid,
                           dedupe_key=f"x:{uuid.uuid4()}", send_at=at(DUE, 9), status="sent", attempts=1))
        await s.commit()
    data = json.loads((await client.get(f"{API}/export/data", headers=own)).content)
    assert all(r["channel"] != "inapp" for r in data["tables"]["notification"])
