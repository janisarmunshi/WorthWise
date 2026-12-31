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


# ---- confirming interest and maturity, closing early, renewing ----

INCOME = "Dividends and interest"
TDS = "Tax deducted (claimable)"


async def _detail(client, own, h):
    return (await client.get(f"{API}/holdings/{h['id']}", headers=own)).json()


async def _events(client, own, h, kind=None, status="waiting"):
    return [e for e in (await _detail(client, own, h))["events"] if (kind is None or e["kind"] == kind) and (status is None or e["status"] == status)]


async def _confirm(client, own, h, ev, **body):
    return await client.post(f"{API}/holdings/{h['id']}/events/{ev['id']}/confirm", json=body, headers=own)


async def _txns(client, own):
    return (await client.get(f"{API}/transactions", headers=own)).json()


async def _txn(client, own, description):
    found = [t for t in await _txns(client, own) if t["description"] == description]
    assert len(found) == 1, [t["description"] for t in await _txns(client, own)]
    return found[0]


async def _lines(client, own, txn):
    """{(account name, direction): amount} for a transaction, plus a check that it balances."""
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    debit = sum(D(ln["amount"]) for ln in txn["lines"] if ln["direction"] == "debit")
    credit = sum(D(ln["amount"]) for ln in txn["lines"] if ln["direction"] == "credit")
    assert debit == credit
    return {(accounts[ln["account_id"]]["name"], ln["direction"]): D(ln["amount"]) for ln in txn["lines"]}


async def _books_agree(client, own, h):
    """The deposit's ledger account holds exactly the card's book balance."""
    detail = await _detail(client, own, h)
    assert await _balance(client, own, h["account_id"]) == D(detail["deposit"]["book_balance"])
    return detail


async def _no_realised_lines(client, own):
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    gains = {i for i, a in accounts.items() if a["name"] == "Realised gains and losses"}
    assert not [ln for t in await _txns(client, own) for ln in t["lines"] if ln["account_id"] in gains]


async def _confirm_quarters(client, own, h):
    for _ in range(3):
        ev = (await _events(client, own, h, "interest"))[0]
        r = await _confirm(client, own, h, ev, amount=ev["expected"])
        assert r.status_code == 200, r.text
        await _books_agree(client, own, h)


async def test_confirming_kept_interest_posts_net_tds_and_gross_income(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    r = await _confirm(client, own, h, q1, amount="1620", tds="180")
    assert r.status_code == 200, r.text
    txn = await _txn(client, own, "Interest: SBI FD")
    assert txn["date"] == "2026-04-01"
    assert await _lines(client, own, txn) == {(INCOME, "credit"): D("1800.00"), ("SBI FD", "debit"): D("1620"), (TDS, "debit"): D("180")}
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    tds = next(a for a in accounts.values() if a["name"] == TDS)
    assert accounts[tds["parent_account_id"]]["code"] == "1300" and D(tds["current_balance"]) == 180
    detail = await _books_agree(client, own, h)
    assert await _balance(client, own, h["account_id"]) == D("101620")
    done = next(e for e in detail["events"] if e["id"] == q1["id"])
    assert done["status"] == "confirmed" and D(done["amount"]) == 1620 and D(done["tds"]) == 180 and done["transaction_id"] == txn["id"]
    nxt = (await _events(client, own, h, "interest"))[0]
    assert nxt["due_date"] == "2026-07-01" and D(nxt["expected"]) == D("1829.16")
    assert [(t["kind"], D(t["amount"])) for t in detail["trades"]][0] == ("interest", D("1620"))


async def test_confirming_late_still_plans_from_the_new_balance(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 20))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    r = await _confirm(client, own, h, q1, amount="1620", tds="180", on="2026-04-10")
    assert r.status_code == 200, r.text
    assert (await _txn(client, own, "Interest: SBI FD"))["date"] == "2026-04-10"
    nxt = (await _events(client, own, h, "interest"))[0]
    assert nxt["due_date"] == "2026-07-01" and D(nxt["expected"]) == D("1829.16")


async def test_paid_out_interest_goes_to_the_bank(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b, deposit={"interest_mode": "paid_quarterly"})
    cash_before = await _balance(client, own, b["cash"])
    q1 = (await _events(client, own, h, "interest"))[0]
    assert (await _confirm(client, own, h, q1, amount="1800")).status_code == 200
    txn = await _txn(client, own, "Interest: SBI FD")
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert await _lines(client, own, txn) == {(accounts[b["cash"]]["name"], "debit"): D("1800"), (INCOME, "credit"): D("1800")}
    assert await _balance(client, own, b["cash"]) == cash_before + 1800
    detail = await _books_agree(client, own, h)
    assert await _balance(client, own, h["account_id"]) == 100000
    assert detail["trades"][0]["kind"] == "dividend" and D(detail["trades"][0]["amount"]) == 1800


async def test_an_event_confirms_once(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    assert (await _confirm(client, own, h, q1, amount="1800")).status_code == 200
    count = len(await _txns(client, own))
    r = await _confirm(client, own, h, q1, amount="1800")
    assert r.status_code == 409 and "already confirmed" in r.json()["detail"]
    assert len(await _txns(client, own)) == count
    await _books_agree(client, own, h)


async def test_confirm_validates_amounts(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    q1, q2 = (await _events(client, own, h, "interest"))[:2]
    count = len(await _txns(client, own))
    assert (await _confirm(client, own, h, q1, amount="-1")).status_code == 422
    assert (await _confirm(client, own, h, q1, amount="1800", tds="-1")).status_code == 422
    r = await _confirm(client, own, h, q2, amount="1800")
    assert r.status_code == 409 and "earlier" in r.json()["detail"]
    rd = await _deposit(client, own, b, name="RD", kind="recurring_deposit", deposit={"amount": "1000", "instalment": "1000"})
    inst = (await _events(client, own, rd, "instalment"))[0]
    assert (await _confirm(client, own, rd, inst, amount="1000")).status_code == 409
    unknown = {"id": str(uuid.uuid4())}
    assert (await _confirm(client, own, h, unknown, amount="1800")).status_code == 404
    assert len(await _txns(client, own)) == count + 1  # only the RD's opening


async def test_maturity_books_the_difference_as_interest_and_pays_out(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2027, 1, 5))
    h = await _deposit(client, own, b)
    await _confirm_quarters(client, own, h)
    assert D((await _detail(client, own, h))["deposit"]["book_balance"]) == D("105497.78")
    cash_before = await _balance(client, own, b["cash"])
    mat = (await _events(client, own, h, "maturity"))[0]
    r = await _confirm(client, own, h, mat, amount="107000", tds="300", pay_account_id=b["cash"])
    assert r.status_code == 200, r.text
    interest = [t for t in await _txns(client, own) if t["description"] == "Interest: SBI FD" and t["date"] == "2027-01-01"]
    assert len(interest) == 1
    assert await _lines(client, own, interest[0]) == {(INCOME, "credit"): D("1802.22"), ("SBI FD", "debit"): D("1502.22"), (TDS, "debit"): D("300")}
    closing = await _txn(client, own, "Matured: SBI FD")
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert await _lines(client, own, closing) == {(accounts[b["cash"]]["name"], "debit"): D("107000"), ("SBI FD", "credit"): D("107000")}
    assert await _balance(client, own, b["cash"]) == cash_before + 107000
    detail = await _books_agree(client, own, h)
    assert await _balance(client, own, h["account_id"]) == 0
    assert D(detail["realised"]) == 0 and detail["deposit"]["closed_on"] == "2027-01-01"
    assert not [e for e in detail["events"] if e["status"] == "waiting"]
    done = next(e for e in detail["events"] if e["kind"] == "maturity")
    assert done["status"] == "confirmed" and done["transaction_id"] == closing["id"]
    assert detail["trades"][0]["kind"] == "sell" and D(detail["trades"][0]["gain"]) == 0
    await _no_realised_lines(client, own)


async def test_early_close_with_a_penalty_books_negative_interest(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 3, 1))
    h = await _deposit(client, own, b)
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-03-01", "amount": "99500", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 200, r.text
    assert await _lines(client, own, await _txn(client, own, "Interest: SBI FD")) == {(INCOME, "debit"): D("500"), ("SBI FD", "credit"): D("500")}
    closing = await _txn(client, own, "Closed early: SBI FD")
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert await _lines(client, own, closing) == {(accounts[b["cash"]]["name"], "debit"): D("99500"), ("SBI FD", "credit"): D("99500")}
    detail = await _books_agree(client, own, h)
    assert await _balance(client, own, h["account_id"]) == 0 and D(detail["realised"]) == 0
    assert detail["deposit"]["closed_on"] == "2026-03-01"
    assert {e["status"] for e in detail["events"]} == {"skipped"}
    await _no_realised_lines(client, own)


async def test_partial_renewal_makes_a_new_deposit_from_the_same_entry(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2027, 1, 5))
    h = await _deposit(client, own, b)
    await _confirm_quarters(client, own, h)
    mat = (await _events(client, own, h, "maturity"))[0]
    terms = {"start_date": "2027-01-01", "maturity_date": "2028-01-01", "rate": "7.5", "amount": "100000", "pay_account_id": b["cash"]}
    r = await _confirm(client, own, h, mat, amount="107396.74", pay_account_id=b["cash"], renew="100000", new_terms=terms)
    assert r.status_code == 200, r.text
    closing = await _txn(client, own, "Matured: SBI FD")
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert await _lines(client, own, closing) == {
        (accounts[b["cash"]]["name"], "debit"): D("7396.74"), ("SBI FD (renewed)", "debit"): D("100000"), ("SBI FD", "credit"): D("107396.74")}
    new = next(x for x in (await client.get(f"{API}/holdings", headers=own)).json() if x["deposit"] and x["deposit"]["renewed_from_id"] == h["id"])
    assert new["name"] == "SBI FD (renewed)" and new["project_id"] == h["project_id"] and new["currency"] == h["currency"]
    nd = await _books_agree(client, own, new)
    assert D(nd["deposit"]["book_balance"]) == 100000 and nd["deposit"]["start_date"] == "2027-01-01" and D(nd["deposit"]["rate"]) == D("7.5")
    assert nd["events"] and all(e["status"] == "waiting" for e in nd["events"]) and nd["events"][-1]["kind"] == "maturity"
    assert [(t["kind"], D(t["amount"]), t["transaction_id"]) for t in nd["trades"]] == [("buy", D("100000"), closing["id"])]
    await _books_agree(client, own, h)
    assert await _balance(client, own, h["account_id"]) == 0
    await _no_realised_lines(client, own)


async def test_renewal_terms_are_checked(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 3, 1))
    h = await _deposit(client, own, b)
    count = len(await _txns(client, own))

    async def close(**body):
        return await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-03-01", "amount": "100000", "pay_account_id": b["cash"], **body}, headers=own)

    assert (await close(renew="100001")).status_code == 422  # more than paid
    assert (await close(renew="5000")).status_code == 422  # no new terms
    terms = {"start_date": "2026-03-01", "maturity_date": "2026-02-01", "rate": "7.5", "amount": "5000", "pay_account_id": b["cash"]}
    assert (await close(renew="5000", new_terms=terms)).status_code == 422  # matures before it starts
    assert (await close(on="2025-12-31")).status_code == 422  # before the opening
    assert len(await _txns(client, own)) == count
    assert (await _detail(client, own, h))["deposit"]["closed_on"] is None


async def test_skipping_events(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    mat = (await _events(client, own, h, "maturity"))[0]
    count = len(await _txns(client, own))
    assert (await client.post(f"{API}/holdings/{h['id']}/events/{mat['id']}/skip", headers=own)).status_code == 409
    r = await client.post(f"{API}/holdings/{h['id']}/events/{q1['id']}/skip", headers=own)
    assert r.status_code == 200, r.text
    assert next(e for e in r.json()["events"] if e["id"] == q1["id"])["status"] == "skipped"
    assert (await client.post(f"{API}/holdings/{h['id']}/events/{q1['id']}/skip", headers=own)).status_code == 409
    assert len(await _txns(client, own)) == count
    nxt = (await _events(client, own, h, "interest"))[0]
    assert nxt["due_date"] == "2026-07-01" and D(nxt["expected"]) == D("1800.00")


async def test_closed_deposit_refuses_confirm_skip_and_close(env, monkeypatch):
    client, sysdb, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 3, 1))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    body = {"on": "2026-03-01", "amount": "99500", "pay_account_id": b["cash"]}
    assert (await client.post(f"{API}/holdings/{h['id']}/close", json=body, headers=own)).status_code == 200
    count = len(await _txns(client, own))
    # put one event back to waiting, so the refusal is for the closed deposit and not the event
    async with sysdb() as s:
        await s.execute(text("UPDATE deposit_event SET status = 'waiting' WHERE id = CAST(:i AS uuid)"), {"i": q1["id"]})
        await s.commit()
    r = await _confirm(client, own, h, q1, amount="1800")
    assert r.status_code == 409 and "closed" in r.json()["detail"]
    r = await client.post(f"{API}/holdings/{h['id']}/events/{q1['id']}/skip", headers=own)
    assert r.status_code == 409 and "closed" in r.json()["detail"]
    r = await client.post(f"{API}/holdings/{h['id']}/close", json=body, headers=own)
    assert r.status_code == 409 and "closed" in r.json()["detail"]
    assert len(await _txns(client, own)) == count


async def test_confirming_needs_full_amounts(env, monkeypatch):
    client, sysdb, _ = env
    own, org, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    sub = f"dep-editor-{uuid.uuid4().hex[:6]}"
    ed = auth(signed(sub, org_id=org, org_role="editor", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/holdings", headers=ed)).status_code == 200
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'editor' FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"), {"p": b["project"], "s": sub})
        await s.commit()
    count = len(await _txns(client, own))
    assert (await _confirm(client, ed, h, q1, amount="1800")).status_code == 403
    assert (await client.post(f"{API}/holdings/{h['id']}/events/{q1['id']}/skip", headers=ed)).status_code == 403
    assert (await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-04-02", "amount": "100000", "pay_account_id": b["cash"]}, headers=ed)).status_code == 403
    assert len(await _txns(client, own)) == count


async def test_closing_where_tds_alone_explains_the_gap(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 3, 1))
    h = await _deposit(client, own, b)
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-03-01", "amount": "99000", "tds": "1000", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 200, r.text
    assert await _lines(client, own, await _txn(client, own, "Interest: SBI FD")) == {(TDS, "debit"): D("1000"), ("SBI FD", "credit"): D("1000")}
    accounts = {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    assert await _lines(client, own, await _txn(client, own, "Closed early: SBI FD")) == {(accounts[b["cash"]]["name"], "debit"): D("99000"), ("SBI FD", "credit"): D("99000")}
    detail = await _books_agree(client, own, h)
    assert await _balance(client, own, h["account_id"]) == 0 and D(detail["realised"]) == 0

# ---- RD instalments on the timer, editing terms ----


def _rd(**over):
    dep = {"rate": "6", "amount": "1000", "instalment": "1000", "start_date": "2026-01-01", "maturity_date": "2026-07-01"}
    dep.update(over.pop("deposit", {}))
    return {"name": "RD", "kind": "recurring_deposit", "deposit": dep} | over


async def test_rd_instalments_post_when_due_and_only_once(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    cash = await _balance(client, own, b["cash"])
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 5))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 2}
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 0}
    detail = await _books_agree(client, own, h)
    assert D(detail["deposit"]["book_balance"]) == 3000 and await _balance(client, own, h["account_id"]) == 3000
    assert await _balance(client, own, b["cash"]) == cash - 2000
    posted = [e for e in detail["events"] if e["kind"] == "instalment" and e["status"] == "confirmed"]
    assert [e["due_date"] for e in posted] == ["2026-02-01", "2026-03-01"]
    assert all(D(e["amount"]) == 1000 and e["transaction_id"] and e["last_error"] is None for e in posted)
    txns = [t for t in await _txns(client, own) if t["description"] == "RD instalment: RD"]
    assert sorted(t["date"] for t in txns) == ["2026-02-01", "2026-03-01"]
    for t in txns:
        assert sorted((ln["account_id"], ln["direction"], D(ln["amount"])) for ln in t["lines"]) == sorted([(h["account_id"], "debit", D("1000")), (b["cash"], "credit", D("1000"))])
    buys = [t for t in detail["trades"] if t["kind"] == "buy"]
    assert len(buys) == 3 and all(D(t["units"]) == D(t["amount"]) for t in buys)
    assert {t["transaction_id"] for t in buys if t["on"] != "2026-01-01"} == {t["id"] for t in txns}


async def test_a_failing_instalment_stops_only_that_deposit(env, monkeypatch):
    client, sysdb, _ = env
    own, _, b = await _setup(client, monkeypatch)
    other, _ = await make_org(client, currency="USD")
    foreign = (await book(client, other))["cash"]  # an account this household can't post to
    bad = await _deposit(client, own, b, **_rd(name="Bad RD"))
    good = await _deposit(client, own, b, **_rd(name="Good RD"))
    async with sysdb() as s:
        await s.execute(text("UPDATE holding SET pay_account_id = CAST(:a AS uuid) WHERE id = CAST(:h AS uuid)"), {"a": foreign, "h": bad["id"]})
        await s.commit()
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 5))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 2}
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 0}
    inst = [e for e in (await _detail(client, own, bad))["events"] if e["kind"] == "instalment"]
    assert inst[0]["status"] == "waiting" and inst[0]["last_error"]
    assert all(e["status"] == "waiting" for e in inst)  # the later ones wait behind it
    assert [e["status"] for e in (await _detail(client, own, good))["events"] if e["kind"] == "instalment"][:2] == ["confirmed", "confirmed"]
    await _books_agree(client, own, bad)
    await _books_agree(client, own, good)


async def test_interest_confirms_after_a_later_instalment(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 4, 10))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 3}
    q1 = (await _events(client, own, h, "interest"))[0]
    assert q1["due_date"] == "2026-04-01"
    r = await _confirm(client, own, h, q1, amount=q1["expected"])
    assert r.status_code == 200, r.text
    assert (await _txn(client, own, "Interest: RD"))["date"] == "2026-04-01"
    await _books_agree(client, own, h)


async def test_closed_deposit_gets_no_more_instalments(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 2, 5))
    h = await _deposit(client, own, b, **_rd())
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 1}
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-02-05", "amount": "2000", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 200, r.text
    count = len(await _txns(client, own))
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 6, 5))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 0}
    assert len(await _txns(client, own)) == count
    await _books_agree(client, own, h)


async def test_editing_terms_rebuilds_only_waiting_events(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    q1 = (await _events(client, own, h, "interest"))[0]
    assert (await _confirm(client, own, h, q1, amount="1800")).status_code == 200
    before = next(e for e in (await _detail(client, own, h))["events"] if e["id"] == q1["id"])
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"rate": "8"}}, headers=own)
    assert r.status_code == 200, r.text
    detail = r.json()
    after = next(e for e in detail["events"] if e["id"] == q1["id"])
    assert after == before and after["status"] == "confirmed" and D(after["amount"]) == 1800
    nxt = (await _events(client, own, h, "interest"))[0]
    assert nxt["due_date"] == "2026-07-01" and D(nxt["expected"]) == D("2036.00")
    assert D(detail["deposit"]["rate"]) == 8
    await _books_agree(client, own, h)
    # a closed deposit can't be edited
    assert (await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-04-02", "amount": "101800", "pay_account_id": b["cash"]}, headers=own)).status_code == 200
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"rate": "9"}}, headers=own)
    assert r.status_code == 409 and "closed" in r.json()["detail"]


async def test_worker_posts_rd_instalments(env, monkeypatch):
    from app.core import db as core_db
    from app.services.recurring_worker import run_once

    client, _, app_sessions = env
    monkeypatch.setattr(core_db, "SessionFactory", app_sessions)
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    assert await run_once(date(2026, 3, 5)) == 2
    assert await run_once(date(2026, 3, 5)) == 0
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 5))
    detail = await _books_agree(client, own, h)
    assert D(detail["deposit"]["book_balance"]) == 3000


async def test_fixing_the_pay_account_lets_the_stuck_instalment_post(env, monkeypatch):
    client, sysdb, _ = env
    own, _, b = await _setup(client, monkeypatch)
    other, _ = await make_org(client, currency="USD")
    foreign = (await book(client, other))["cash"]
    h = await _deposit(client, own, b, **_rd())
    async with sysdb() as s:
        await s.execute(text("UPDATE holding SET pay_account_id = CAST(:a AS uuid) WHERE id = CAST(:h AS uuid)"), {"a": foreign, "h": h["id"]})
        await s.commit()
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 5))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 0}
    for bad in (foreign, b["expense"]):
        r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"pay_account_id": bad}}, headers=own)
        assert r.status_code == 422, r.text
    assert (await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"pay_account_id": None}}, headers=own)).status_code == 422
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"pay_account_id": b["cash"]}}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 2}
    detail = await _books_agree(client, own, h)
    assert D(detail["deposit"]["book_balance"]) == 3000 and detail["deposit"]["pay_account_id"] == b["cash"]


async def test_maturity_must_follow_posted_instalments(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 5, 5))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 4}
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"maturity_date": "2026-04-15"}}, headers=own)
    assert r.status_code == 422, r.text
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"maturity_date": "2026-06-15"}}, headers=own)
    assert r.status_code == 200, r.text


async def test_upcoming_lists_waiting_events_and_overdue_first(env, monkeypatch):
    client, sysdb, _ = env
    own, org, b = await _setup(client, monkeypatch, today=date(2026, 4, 10))
    h = await _deposit(client, own, b)
    r = await client.get(f"{API}/deposits/upcoming", headers=own)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert [(x["kind"], x["due_date"], x["overdue"]) for x in rows] == [("interest", "2026-04-01", True)]
    assert rows[0]["holding_id"] == h["id"] and rows[0]["holding_name"] == "SBI FD" and D(rows[0]["expected"]) == D("1800.00") and rows[0]["currency"] == "USD"
    assert rows[0]["event_id"]
    # a longer window reaches the next quarter, still sorted by date
    wide = (await client.get(f"{API}/deposits/upcoming?days=100", headers=own)).json()
    assert [(x["due_date"], x["overdue"]) for x in wide] == [("2026-04-01", True), ("2026-07-01", False)]
    # confirmed events drop off
    ev = (await _events(client, own, h, "interest"))[0]
    assert (await _confirm(client, own, h, ev, amount=ev["expected"])).status_code == 200
    assert [x["due_date"] for x in (await client.get(f"{API}/deposits/upcoming?days=100", headers=own)).json()] == ["2026-07-01"]

    sub = f"up-viewer-{uuid.uuid4().hex[:6]}"
    viewer = auth(signed(sub, org_id=org, org_role="viewer", permissions=["report.view", "transaction.view_shadow"]))
    assert (await client.get(f"{API}/deposits/upcoming?days=100", headers=viewer)).json() == []
    async with sysdb() as s:
        await s.execute(text(
            "INSERT INTO member_project_access (id, member_id, project_id, access_level) "
            "SELECT gen_random_uuid(), m.id, CAST(:p AS uuid), 'viewer' FROM household_member m "
            "JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = :s"), {"p": b["project"], "s": sub})
        await s.commit()
    assert (await client.get(f"{API}/deposits/upcoming?days=100", headers=viewer)).json() == []


async def test_upcoming_leaves_out_closed_deposits(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 10))
    h = await _deposit(client, own, b)
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-04-10", "amount": "100000", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 200, r.text
    assert (await client.get(f"{API}/deposits/upcoming?days=366", headers=own)).json() == []


# ---- final review fixes ----


async def test_an_rd_will_not_close_over_an_unposted_instalment(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 5))
    count = len(await _txns(client, own))
    body = {"on": "2026-03-05", "amount": "3010", "pay_account_id": b["cash"]}
    r = await client.post(f"{API}/holdings/{h['id']}/close", json=body, headers=own)
    assert r.status_code == 409 and "instalment of 2026-02-01" in r.json()["detail"], r.text
    assert len(await _txns(client, own)) == count
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 2}
    r = await client.post(f"{API}/holdings/{h['id']}/close", json=body, headers=own)
    assert r.status_code == 200, r.text
    interest = await _lines(client, own, await _txn(client, own, "Interest: RD"))
    assert interest[(INCOME, "credit")] == D("10")  # only what the bank paid above the 3000 put in
    await _books_agree(client, own, h)


async def test_two_deposits_cannot_share_a_name(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    await _deposit(client, own, b)
    count = len(await _txns(client, own))
    r = await client.post(f"{API}/holdings", json=_body(b), headers=own)
    assert r.status_code == 422 and "different name" in r.json()["detail"], r.text
    assert len(await _txns(client, own)) == count
    assert len((await client.get(f"{API}/holdings", headers=own)).json()) == 1


async def _plain(client, own, b, **over):
    body = {"name": "SBI FD", "kind": "fixed_deposit", "project_id": b["project"], "currency": "USD"}
    body.update(over)
    return await client.post(f"{API}/holdings", json=body, headers=own)


async def test_an_ordinary_holding_cannot_take_a_deposits_name(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b)
    for kind in ("fixed_deposit", "mutual_fund"):
        r = await _plain(client, own, b, kind=kind)
        assert r.status_code == 422 and "different name" in r.json()["detail"], r.text
    assert [x["id"] for x in (await client.get(f"{API}/holdings", headers=own)).json()] == [h["id"]]
    assert await _balance(client, own, h["account_id"]) == 100000
    # any other name is fine, and gets an account of its own
    r = await _plain(client, own, b, name="SBI FD 2")
    assert r.status_code == 201 and r.json()["account_id"] != h["account_id"], r.text


async def test_ordinary_holdings_may_still_share_a_name(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    first, second = await _plain(client, own, b, kind="mutual_fund"), await _plain(client, own, b, kind="mutual_fund")
    assert first.status_code == second.status_code == 201
    assert first.json()["account_id"] == second.json()["account_id"]


async def test_terms_cannot_be_added_to_a_holding_that_shares_its_account(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    first, second = (await _plain(client, own, b)).json(), (await _plain(client, own, b)).json()
    assert first["account_id"] == second["account_id"]
    r = await client.post(f"{API}/holdings/{first['id']}/trades", json={"kind": "buy", "on": "2026-01-01", "units": "50000", "amount": "50000", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 201, r.text
    terms = {"deposit": {"rate": "7.2", "maturity_date": "2027-01-01", "start_date": "2026-01-01"}}
    r = await client.patch(f"{API}/holdings/{first['id']}", json=terms, headers=own)
    assert r.status_code == 422 and "another holding called SBI FD" in r.json()["detail"], r.text
    # with the other one gone the account is its own again
    assert (await client.delete(f"{API}/holdings/{second['id']}", headers=own)).status_code == 204
    r = await client.patch(f"{API}/holdings/{first['id']}", json=terms, headers=own)
    assert r.status_code == 200, r.text


async def test_adding_terms_later_plans_from_today_on_the_balance(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    r = await client.post(f"{API}/holdings", json={"name": "Old FD", "kind": "fixed_deposit", "project_id": b["project"], "currency": "USD"}, headers=own)
    assert r.status_code == 201, r.text
    h = r.json()
    r = await client.post(f"{API}/holdings/{h['id']}/trades", json={"kind": "buy", "on": "2026-01-01", "units": "50000", "amount": "50000", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 201, r.text
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 1))
    count = len(await _txns(client, own))
    terms = {"rate": "7.2", "maturity_date": "2027-01-01", "start_date": "2026-01-01"}
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": terms}, headers=own)
    assert r.status_code == 200, r.text
    detail = r.json()
    assert len(await _txns(client, own)) == count  # nothing posted
    assert detail["deposit"]["schedule_from"] == "2026-03-01" and detail["deposit"]["start_date"] == "2026-01-01"
    assert D(detail["deposit"]["book_balance"]) == 50000 and D(detail["deposit"]["principal"]) == 50000
    assert all(e["due_date"] > "2026-03-01" and e["status"] == "waiting" for e in detail["events"])
    assert [(e["kind"], e["due_date"], D(e["expected"])) for e in detail["events"]][0] == ("interest", "2026-04-01", D("305.75"))  # 50000 x 7.2% x 31/365
    assert detail["events"][-1]["kind"] == "maturity"
    await _books_agree(client, own, h)
    # once it has terms, a second set is an edit, and a plain holding of another kind takes none
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"rate": "8"}}, headers=own)
    assert r.status_code == 200, r.text
    stock = (await client.post(f"{API}/holdings", json={"name": "Shares", "kind": "stock", "project_id": b["project"], "currency": "USD"}, headers=own)).json()
    assert (await client.patch(f"{API}/holdings/{stock['id']}", json={"deposit": terms}, headers=own)).status_code == 422


async def test_adding_terms_later_is_checked(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = (await client.post(f"{API}/holdings", json={"name": "Old RD", "kind": "recurring_deposit", "project_id": b["project"], "currency": "USD"}, headers=own)).json()
    base = {"rate": "6", "maturity_date": "2027-01-01", "instalment": "1000", "pay_account_id": b["cash"]}
    # nothing held yet
    assert (await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": base}, headers=own)).status_code == 422
    await client.post(f"{API}/holdings/{h['id']}/trades", json={"kind": "buy", "on": "2026-01-01", "units": "1000", "amount": "1000", "pay_account_id": b["cash"]}, headers=own)
    for bad in ({"maturity_date": None}, {"rate": None}, {"instalment": None}, {"pay_account_id": None}, {"maturity_date": "2025-12-01"}, {"start_date": "2026-02-01"}):
        sent = {k: v for k, v in (base | bad).items() if v is not None}
        r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": sent}, headers=own)
        assert r.status_code == 422, (bad, r.text)
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": base}, headers=own)
    assert r.status_code == 200, r.text
    first = r.json()["events"][0]
    assert (first["kind"], first["due_date"]) == ("instalment", "2026-02-01")


async def test_a_running_fd_paying_out_interest_needs_its_account(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 5, 1))
    r = await client.post(f"{API}/holdings", json=_body(b, deposit={"running": True, "interest_mode": "paid_quarterly", "pay_account_id": None}), headers=own)
    assert r.status_code == 422, r.text
    await _deposit(client, own, b, deposit={"running": True, "interest_mode": "paid_quarterly"})


async def test_pay_account_rule_is_the_same_on_create_and_edit(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    r = await client.post(f"{API}/holdings", json=_body(b, **_rd(deposit={"pay_account_id": b["expense"]})), headers=own)
    assert r.status_code == 422, r.text
    h = await _deposit(client, own, b, **_rd(deposit={"pay_account_id": b["card"]}))  # an RD paid from a credit card
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"pay_account_id": b["card"], "rate": "6.5"}}, headers=own)
    assert r.status_code == 200, r.text


async def test_deposit_closures_are_not_listed_as_sales(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 3, 1))
    h = await _deposit(client, own, b)
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-03-01", "amount": "100500", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 200, r.text
    report = (await client.get(f"{API}/portfolio/gains?date_from=2026-01-01&date_to=2026-12-31", headers=own)).json()
    assert report["rows"] == []


async def test_value_now_stops_accruing_at_maturity(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b)
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2027, 3, 1))  # matured, not yet confirmed
    detail = await _detail(client, own, h)
    assert D(detail["market_value"]) == D("107200.00")  # 100000 x 7.2% for the one year to maturity


async def test_skipped_instalment_leaves_the_maturity_estimate(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    before = D((await _events(client, own, h, "maturity"))[0]["expected"])
    feb = next(e for e in await _events(client, own, h, "instalment") if e["due_date"] == "2026-02-01")
    r = await client.post(f"{API}/holdings/{h['id']}/events/{feb['id']}/skip", headers=own)
    assert r.status_code == 200, r.text
    after = D((await _events(client, own, h, "maturity"))[0]["expected"])
    assert before - after > 1000, (before, after)
    assert D((await _events(client, own, h, "interest"))[0]["expected"]) == D("20.10")


async def test_an_instalment_deleted_mid_run_does_not_stop_the_pass(env, monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy import delete, select

    from app.models.holding import DepositEvent, Holding
    from app.services.deposit_posting import post_due_instalments

    client, sysdb, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    hid = uuid.UUID(h["id"])
    async with sysdb() as s:
        holding = (await s.execute(select(Holding).where(Holding.id == hid))).scalar_one()

        class Racing:
            """The session, with a rebuild deleting the due instalment just after the scan."""

            def __init__(self):
                self.calls = 0

            async def execute(self, *a, **k):
                result = await s.execute(*a, **k)
                self.calls += 1
                if self.calls == 1:
                    await s.execute(delete(DepositEvent).where(DepositEvent.holding_id == hid, DepositEvent.kind == "instalment", DepositEvent.due_date <= date(2026, 2, 5)))
                return result

            async def flush(self):
                await s.flush()

        ctx = SimpleNamespace(db=Racing(), household_id=holding.household_id, can_access_project=lambda *a: True, sees_full_amounts=lambda *a: True)
        assert await post_due_instalments(ctx, date(2026, 2, 5)) == 0
        await s.rollback()


# ---- interest the bank added before the deposit had its terms ----


async def _old_fd(client, own, b, amount="50000"):
    r = await client.post(f"{API}/holdings", json={"name": "Old FD", "kind": "fixed_deposit", "project_id": b["project"], "currency": "USD"}, headers=own)
    h = r.json()
    r = await client.post(f"{API}/holdings/{h['id']}/trades", json={"kind": "buy", "on": "2026-01-01", "units": amount, "amount": amount, "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 201, r.text
    return h


async def test_the_balance_the_bank_shows_books_the_interest_so_far(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _old_fd(client, own, b)
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 9, 1))
    count = len(await _txns(client, own))
    terms = {"rate": "7.2", "maturity_date": "2027-01-01", "start_date": "2026-01-01", "balance_today": "51800"}
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": terms}, headers=own)
    assert r.status_code == 200, r.text
    detail = await _books_agree(client, own, h)
    assert D(detail["deposit"]["book_balance"]) == 51800 and D(detail["deposit"]["principal"]) == 50000
    txns = await _txns(client, own)
    assert len(txns) == count + 1
    booked = next(t for t in txns if t["description"] == "Interest: Old FD")
    assert booked["date"] == "2026-09-01" and booked["status"] == "posted"
    income = {a["name"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}["Dividends and interest"]
    assert sorted((ln["direction"], D(ln["amount"]), ln["account_id"] == income["id"]) for ln in booked["lines"]) == [
        ("credit", D("1800"), True), ("debit", D("1800"), False)]
    # the schedule plans its next interest from the bank's balance: 51800 x 7.2% x 30/365
    first = detail["events"][0]
    assert (first["kind"], first["due_date"], D(first["expected"])) == ("interest", "2026-10-01", D("306.54"))


async def test_the_balance_the_bank_shows_is_checked(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _old_fd(client, own, b)
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 9, 1))
    count = len(await _txns(client, own))
    base = {"rate": "7.2", "maturity_date": "2027-01-01"}
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": base | {"balance_today": "49000"}}, headers=own)
    assert r.status_code == 422 and "less than" in r.json()["detail"], r.text
    assert (await _detail(client, own, h))["deposit"] is None and len(await _txns(client, own)) == count
    # the same as recorded: nothing to book
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": base | {"balance_today": "50000"}}, headers=own)
    assert r.status_code == 200, r.text
    assert len(await _txns(client, own)) == count
    # only when the details are first added: afterwards interest is confirmed date by date
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"balance_today": "52000"}}, headers=own)
    assert r.status_code == 422, r.text


async def test_confirming_or_closing_refuses_a_pay_account_that_is_not_a_bank_or_card(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b, deposit={"interest_mode": "paid_quarterly"})
    txns_before = len(await _txns(client, own))
    q1 = (await _events(client, own, h, "interest"))[0]
    r = await _confirm(client, own, h, q1, amount="1800", pay_account_id=b["expense"])
    assert r.status_code == 422, r.text
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-04-02", "amount": "100500", "pay_account_id": b["expense"]}, headers=own)
    assert r.status_code == 422, r.text
    assert len(await _txns(client, own)) == txns_before
    assert (await _events(client, own, h, "interest"))[0]["id"] == q1["id"]  # still waiting


async def test_a_full_renewal_moves_everything_into_the_new_deposit(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2027, 1, 5))
    h = await _deposit(client, own, b)
    await _confirm_quarters(client, own, h)
    cash_before = await _balance(client, own, b["cash"])
    mat = (await _events(client, own, h, "maturity"))[0]
    terms = {"start_date": "2027-01-01", "maturity_date": "2028-01-01", "rate": "7.5", "amount": "1", "pay_account_id": b["cash"], "deposit_ref": "SBI 5678"}
    r = await _confirm(client, own, h, mat, amount="107396.74", renew="107396.74", new_terms=terms)
    assert r.status_code == 200, r.text
    closing = await _txn(client, own, "Matured: SBI FD")
    assert await _lines(client, own, closing) == {("SBI 5678", "debit"): D("107396.74"), ("SBI FD", "credit"): D("107396.74")}
    assert await _balance(client, own, b["cash"]) == cash_before
    new = next(x for x in (await client.get(f"{API}/holdings", headers=own)).json() if x["deposit"] and x["deposit"]["renewed_from_id"] == h["id"])
    nd = await _books_agree(client, own, new)
    assert D(nd["deposit"]["book_balance"]) == D("107396.74") and nd["deposit"]["closed_on"] is None
    assert (await _detail(client, own, h))["deposit"]["closed_on"] == "2027-01-01"
    await _no_realised_lines(client, own)


async def test_confirming_or_closing_refuses_a_date_after_today(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    count = len(await _txns(client, own))
    q1 = (await _events(client, own, h, "interest"))[0]
    r = await _confirm(client, own, h, q1, amount="1800", on="2026-04-05")
    assert r.status_code == 422 and "after today" in r.json()["detail"]
    r = await client.post(f"{API}/holdings/{h['id']}/close", json={"on": "2026-04-10", "amount": "100000", "pay_account_id": b["cash"]}, headers=own)
    assert r.status_code == 422 and "after today" in r.json()["detail"]
    assert (await _confirm(client, own, h, q1, amount="1800")).status_code == 200
    q2 = (await _events(client, own, h, "interest"))[0]
    assert q2["due_date"] == "2026-07-01"
    r = await _confirm(client, own, h, q2, amount="1800")  # its due date has not come yet
    assert r.status_code == 422 and "after today" in r.json()["detail"]
    assert len(await _txns(client, own)) == count + 1


async def test_interest_cannot_be_dated_before_the_deposit_opened(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    count = len(await _txns(client, own))
    q1 = (await _events(client, own, h, "interest"))[0]
    r = await _confirm(client, own, h, q1, amount="1800", on="2025-12-31")
    assert r.status_code == 422 and "2026-01-01" in r.json()["detail"]
    assert len(await _txns(client, own)) == count
    assert (await _events(client, own, h, "interest"))[0]["id"] == q1["id"]


async def test_an_interest_date_does_not_take_a_renewal(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b)
    count = len(await _txns(client, own))
    q1 = (await _events(client, own, h, "interest"))[0]
    terms = {"start_date": "2026-04-01", "maturity_date": "2027-04-01", "rate": "7.5", "amount": "1", "pay_account_id": b["cash"]}
    r = await _confirm(client, own, h, q1, amount="1800", renew="1800", new_terms=terms)
    assert r.status_code == 422 and "maturity" in r.json()["detail"]
    assert len(await _txns(client, own)) == count


async def test_value_now_accrues_each_instalment_from_the_day_it_was_paid(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b, **_rd())
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 3, 15))
    assert (await client.post(f"{API}/holdings/deposits/run-due", headers=own)).json() == {"posted": 2}
    detail = await _detail(client, own, h)
    assert D(detail["deposit"]["book_balance"]) == 3000
    # 1000 from 1 Jan (73 days) + 1000 from 1 Feb (42 days) + 1000 from 1 Mar (14 days), at 6%
    assert D(detail["market_value"]) == D("3021.20")


async def test_a_date_that_is_already_today_east_of_the_server_is_accepted(env, monkeypatch):
    # the server's day is UTC; in India it is already the next day for several hours
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 3, 31))
    h = await _deposit(client, own, b, deposit={"start_date": "2026-01-01"})
    q1 = (await _events(client, own, h, "interest"))[0]
    assert q1["due_date"] == "2026-04-01"
    r = await _confirm(client, own, h, q1, amount="1800")
    assert r.status_code == 200, r.text


async def test_interest_that_was_all_tax_still_settles_the_round(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch, today=date(2026, 4, 2))
    h = await _deposit(client, own, b, deposit={"interest_mode": "paid_quarterly"})
    q1 = (await _events(client, own, h, "interest"))[0]
    assert (await _confirm(client, own, h, q1, amount="0", tds="1800")).status_code == 200
    monkeypatch.setattr(holdings_api, "_today", lambda: date(2026, 5, 1))
    # 100000 at 7.2% from 1 Apr (30 days), not from 1 Jan
    assert D((await _detail(client, own, h))["market_value"]) == D("100591.78")
    listed = next(x for x in (await client.get(f"{API}/holdings", headers=own)).json() if x["id"] == h["id"])
    assert D(listed["market_value"]) == D("100591.78")
    portfolio = (await client.get(f"{API}/portfolio", headers=own)).json()
    assert D(portfolio["value"]) == D("100591.78")


async def test_changing_only_the_reference_or_account_keeps_the_schedule(env, monkeypatch):
    client, _, _ = env
    own, _, b = await _setup(client, monkeypatch)
    h = await _deposit(client, own, b)
    before = [(e["id"], e["expected"]) for e in await _events(client, own, h)]
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"deposit_ref": "SBI 9999", "pay_account_id": b["cash"], "rate": "7.2"}}, headers=own)
    assert r.status_code == 200, r.text
    assert [(e["id"], e["expected"]) for e in await _events(client, own, h)] == before
    assert (await _detail(client, own, h))["deposit"]["deposit_ref"] == "SBI 9999"
    r = await client.patch(f"{API}/holdings/{h['id']}", json={"deposit": {"rate": "7.5"}}, headers=own)
    assert r.status_code == 200, r.text
    assert [e["id"] for e in await _events(client, own, h)] != [i for i, _ in before]
