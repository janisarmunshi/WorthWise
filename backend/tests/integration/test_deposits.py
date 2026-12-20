"""Fixed and recurring deposits: opening them, their planned schedule, and their estimated value."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import text

from app.api.v1 import holdings as holdings_api
from tests.integration.helpers import API, auth, book, make_org, signed

D = Decimal


def _body(b, **over):
    deposit = {
        "deposit_ref": "SBI 1234", "start_date": "2026-01-01", "maturity_date": "2027-01-01", "rate": "7.2",
        "compounding": "quarterly", "interest_mode": "kept", "amount": "100000", "pay_account_id": b["cash"],
    }
    deposit.update(over.pop("deposit", {}))
    body = {"name": "SBI FD", "kind": "fixed_deposit", "project_id": b["project"], "currency": "USD", "deposit": deposit}
    body.update(over)
    return body


async def _deposit(client, own, b, **over):
    r = await client.post(f"{API}/holdings", json=_body(b, **over), headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def _setup(client, monkeypatch, today=date(2026, 1, 1)):
    monkeypatch.setattr(holdings_api, "_today", lambda: today)
    own, org = await make_org(client, currency="USD")
    return own, org, await book(client, own)


async def _balance(client, own, account_id):
    return next(D(a["current_balance"]) for a in (await client.get(f"{API}/accounts", headers=own)).json() if a["id"] == account_id)


async def test_an_fd_posts_its_principal_and_plans_its_events(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    cash_before = await _balance(client, own, b["cash"])
    h = await _deposit(client, own, b)
    assert await _balance(client, own, h["account_id"]) == 100000
    assert await _balance(client, own, b["cash"]) == cash_before - 100000
    detail = (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()
    assert [(e["kind"], e["due_date"], D(e["expected"])) for e in detail["events"]] == [
        ("interest", "2026-04-01", D("1800.00")), ("interest", "2026-07-01", D("1832.40")),
        ("interest", "2026-10-01", D("1865.38")), ("maturity", "2027-01-01", D("107396.74"))]
    assert all(e["status"] == "waiting" and e["overdue"] is False for e in detail["events"])
    dep = detail["deposit"]
    assert dep["next_event"]["due_date"] == "2026-04-01" and dep["waiting_to_confirm"] == 0
    assert D(dep["book_balance"]) == 100000 and D(dep["principal"]) == 100000 and dep["closed_on"] is None
    txn = next(t for t in (await client.get(f"{API}/transactions", headers=own)).json() if t["lines"] and any(ln["account_id"] == h["account_id"] for ln in t["lines"]))
    assert txn["date"] == "2026-01-01"


async def test_value_now_is_book_plus_accrued_and_marked_estimate(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 2, 1))
    h = await _deposit(client, own, b)
    assert D(h["market_value"]) == D("100611.51") and h["estimated"] is True and D(h["cost"]) == 100000
    assert h["price"] is None and D(h["unrealised"]) == D("611.51")
    listed = (await client.get(f"{API}/holdings", headers=own)).json()
    assert D(listed[0]["market_value"]) == D("100611.51")


async def test_a_running_rd_starts_from_today_against_opening_equity(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 5, 1))
    cash_before = await _balance(client, own, b["cash"])
    h = await _deposit(client, own, b, name="Post office RD", kind="recurring_deposit", deposit={
        "running": True, "amount": "4000", "instalment": "1000", "start_date": "2026-01-01", "maturity_date": "2027-01-01", "pay_account_id": b["cash"]})
    detail = (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()
    first = detail["events"][0]
    assert (first["kind"], first["due_date"]) == ("instalment", "2026-06-01")
    assert D(detail["deposit"]["book_balance"]) == 4000
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    txn = next(t for t in (await client.get(f"{API}/transactions", headers=own)).json() if any(ln["account_id"] == h["account_id"] for ln in t["lines"]))
    assert txn["date"] == "2026-05-01"
    credit = next(ln for ln in txn["lines"] if ln["direction"] == "credit")
    assert accounts[credit["account_id"]]["name"] == "Opening Balance" and D(credit["amount"]) == 4000
    assert await _balance(client, own, b["cash"]) == cash_before  # cash untouched


async def test_a_running_opening_posts_no_income(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 5, 1))
    h = await _deposit(client, own, b, deposit={"running": True, "amount": "101800", "pay_account_id": None})
    assert await _balance(client, own, h["account_id"]) == 101800
    detail = (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()
    assert D(detail["income"]) == 0 and D(detail["deposit"]["principal"]) == 101800
    assert [(t["kind"], D(t["amount"])) for t in detail["trades"]] == [("buy", D("101800"))]


async def test_deposit_fields_are_checked(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)

    async def code(**over):
        return (await client.post(f"{API}/holdings", json=_body(b, **over), headers=own)).status_code

    assert await code(kind="recurring_deposit") == 422  # an RD needs an instalment
    assert await code(deposit={"instalment": "1000"}) == 422  # an FD takes none
    assert await code(deposit={"maturity_date": "2025-12-01"}) == 422
    assert await code(deposit={"rate": "0"}) == 422 and await code(deposit={"rate": "51"}) == 422
    assert await code(deposit={"pay_account_id": None}) == 422  # needs an account unless running
    assert await code(kind="stock") == 422  # deposit sent on a stock
    assert await code(kind="recurring_deposit", deposit={"instalment": "1000", "running": True, "pay_account_id": None}) == 422  # an RD's instalments need an account
    assert await code(kind="recurring_deposit", deposit={"instalment": "1000"}) == 201


async def test_trades_cannot_be_added_by_hand_to_a_deposit(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b)
    r = await client.post(f"{API}/holdings/{h['id']}/trades", json={"kind": "buy", "on": "2026-02-01", "units": "10", "amount": "10", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 422 and "schedule" in r.json()["detail"]


async def test_a_viewer_without_full_amounts_does_not_see_deposits(env, monkeypatch):
    client, sysdb, _ = env
    own, org, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b)
    sub = f"dep-viewer-{uuid.uuid4().hex[:6]}"
    viewer = auth(signed(sub, org_id=org, org_role="viewer", permissions=["report.view", "transaction.view_shadow"]))
    assert (await client.get(f"{API}/holdings", headers=viewer)).json() == []

    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'viewer' FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"), {"p": b["project"], "s": sub})
        await s.commit()
    assert (await client.get(f"{API}/holdings", headers=viewer)).json() == []
    assert (await client.get(f"{API}/holdings/{h['id']}", headers=viewer)).status_code == 404


async def test_rebuild_counts_posted_instalments_once(env, monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy import select

    from app.models.holding import DepositEvent, Holding, HoldingTrade
    from app.services.deposit_posting import rebuild

    client, sysdb, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, name="RD", kind="recurring_deposit", deposit={
        "rate": "6", "amount": "1000", "instalment": "1000", "maturity_date": "2026-07-01"})
    hid = uuid.UUID(h["id"])
    async with sysdb() as s:
        holding = (await s.execute(select(Holding).where(Holding.id == hid))).scalar_one()
        # the 1 Feb and 1 Mar instalments were posted: confirmed events with their buy trades
        for due in (date(2026, 2, 1), date(2026, 3, 1)):
            ev = (await s.execute(select(DepositEvent).where(DepositEvent.holding_id == hid, DepositEvent.kind == "instalment", DepositEvent.due_date == due))).scalar_one()
            ev.status, ev.amount = "confirmed", D("1000")
            s.add(HoldingTrade(household_id=holding.household_id, holding_id=hid, on=due, kind="buy", units=D("1000"), amount=D("1000")))
        await s.flush()
        await rebuild(SimpleNamespace(db=s), holding, date(2026, 3, 15))
        await s.commit()
    detail = (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()
    rows = [(e["kind"], e["due_date"], e["status"]) for e in detail["events"]]
    assert rows.count(("instalment", "2026-02-01", "confirmed")) == 1 and rows.count(("instalment", "2026-03-01", "confirmed")) == 1
    assert not [r for r in rows if r[0] == "instalment" and r[1] in ("2026-02-01", "2026-03-01") and r[2] == "waiting"]
    first = next(e for e in detail["events"] if e["kind"] == "interest")
    assert first["due_date"] == "2026-04-01" and D(first["expected"]) == D("29.80")


async def test_opening_a_deposit_needs_full_amounts(env, monkeypatch):
    client, sysdb, _ = env
    own, org, b = await _setup(client, monkeypatch)
    sub = f"dep-editor-{uuid.uuid4().hex[:6]}"
    ed = auth(signed(sub, org_id=org, org_role="editor", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/holdings", headers=ed)).status_code == 200  # makes the member
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"), {"p": b["project"], "s": sub})
        await s.commit()
    txns_before = len((await client.get(f"{API}/transactions", headers=own)).json())
    r = await client.post(f"{API}/holdings", json=_body(b), headers=ed)
    assert r.status_code == 403 and "full amounts" in r.json()["detail"]
    assert (await client.get(f"{API}/holdings", headers=own)).json() == []
    assert len((await client.get(f"{API}/transactions", headers=own)).json()) == txns_before


async def test_rebuild_keeps_an_earlier_waiting_instalment(env, monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy import select

    from app.models.holding import DepositEvent, Holding
    from app.services.deposit_posting import rebuild

    client, sysdb, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, name="RD", kind="recurring_deposit", deposit={
        "rate": "6", "amount": "1000", "instalment": "1000", "maturity_date": "2026-07-01"})
    hid = uuid.UUID(h["id"])
    async with sysdb() as s:
        holding = (await s.execute(select(Holding).where(Holding.id == hid))).scalar_one()
        evs = list((await s.execute(select(DepositEvent).where(DepositEvent.holding_id == hid))).scalars())
        # the 1 Feb instalment failed to post and still waits; the 1 Apr interest was confirmed
        feb = next(e for e in evs if e.kind == "instalment" and e.due_date == date(2026, 2, 1))
        feb.last_error = "account closed"
        next(e for e in evs if e.kind == "interest" and e.due_date == date(2026, 4, 1)).status = "confirmed"
        await s.flush()
        await rebuild(SimpleNamespace(db=s), holding, date(2026, 4, 15))
        await s.commit()
    rows = (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()["events"]
    kept = [e for e in rows if e["kind"] == "instalment" and e["due_date"] == "2026-02-01"]
    assert len(kept) == 1 and kept[0]["status"] == "waiting" and kept[0]["last_error"] == "account closed"
