"""Entries received or paid in advance for a later month, and the clearing entry the app makes."""
from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import select

from app.models.enums import AccountType
from app.models.household import Household
from app.models.transaction import Transaction
from app.services import system_accounts
from app.services.plan import period_of, shift_period
from tests.integration.helpers import (
    API, TEST_DB_URL, add_rate, auth, book, dev, make_org, post_lines, set_org_currency, signed, without_ids,
)

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")


async def _household_id(sysdb):
    async with sysdb() as s:
        return (await s.execute(select(Household.id))).scalars().one()


async def test_advance_accounts_are_made_once_and_locked(env):
    client, sysdb, _ = env
    own, _ = await make_org(client)
    await book(client, own)
    hid = await _household_id(sysdb)
    async with sysdb() as s, s.begin():
        got = await system_accounts.ensure_advance_received(s, hid)
        again = await system_accounts.ensure_advance_received(s, hid)
        paid = await system_accounts.ensure_advance_paid(s, hid)
        assert got.id == again.id
        assert (got.name, got.type, got.system_locked) == ("Received in advance", AccountType.liability, True)
        assert (paid.name, paid.type, paid.system_locked) == ("Paid in advance", AccountType.asset, True)
        assert got.code.startswith("2") and paid.code.startswith("1")


async def test_nobody_posts_to_advance_accounts_by_hand(env):
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    hid = await _household_id(sysdb)
    async with sysdb() as s, s.begin():
        received = (await system_accounts.ensure_advance_received(s, hid)).id
        paid = (await system_accounts.ensure_advance_paid(s, hid)).id
    for account in (received, paid):
        for status in ("posted", "draft"):
            r = await post_lines(client, own, b["project"], [(str(account), "debit", "5"), (b["cash"], "credit", "5")], status=status)
            assert r.status_code == 400, r.text
            assert "advance" in r.json()["detail"]


NOW = period_of(date.today())
LAST = shift_period(NOW, -1)
NEXT = shift_period(NOW, 1)


def _month_name(period: str) -> str:
    return date.fromisoformat(f"{period}-01").strftime("%B %Y")


async def _advance(client, headers, b, *, amount="10120", day=None, month=NOW, kind="income", status="posted", **extra):
    """Money received (income) or paid (expense) on ``day`` for ``month``; returns the response."""
    pl = b["income"] if kind == "income" else b["expense"]
    lines = [(b["cash"], "debit", amount), (pl, "credit", amount)] if kind == "income" else \
        [(pl, "debit", amount), (b["cash"], "credit", amount)]
    return await post_lines(client, headers, b["project"], lines, day=day or f"{LAST}-18", status=status,
                            description="LLA", advance_month=f"{month}-01" if month else None, **extra)


async def _get(client, headers, txn_id):
    r = await client.get(f"{API}/transactions/{txn_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def _accounts(client, headers):
    return {a["id"]: a for a in (await client.get(f"{API}/accounts", headers=headers)).json()}


def _amounts(t):
    return sorted((ln["account_id"], ln["direction"], float(ln["amount"])) for ln in t["lines"])


async def test_received_in_advance_lands_in_the_chosen_month(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    r = await _advance(client, own, b)
    assert r.status_code == 201, r.text
    orig = r.json()
    accounts = await _accounts(client, own)
    advance = next(ln["account_id"] for ln in orig["lines"] if ln["account_id"] != b["cash"])
    assert accounts[advance]["name"] == "Received in advance"
    assert orig["advance_month"] == NOW and orig["advance_entry_id"]
    clearing = await _get(client, own, orig["advance_entry_id"])
    assert clearing["date"] == f"{NOW}-01" and clearing["status"] == "posted"
    assert clearing["description"] == f"Advance for {_month_name(NOW)}: LLA"
    assert clearing["advance_of_id"] == orig["id"]
    assert _amounts(clearing) == sorted([(advance, "debit", 10120.0), (b["income"], "credit", 10120.0)])
    plans = {}
    for period in (LAST, NOW):
        p = await client.get(f"{API}/plans/{b['project']}", params={"period": period}, headers=own)
        assert p.status_code == 200, p.text
        plans[period] = float(p.json()["totals"]["income"]["actual"])
    assert plans == {LAST: 0, NOW: 10120}
    flow = await client.get(f"{API}/plans/cash-flow", params={"project_id": b["project"], "months_back": 1}, headers=own)
    months = {m["month"]: m for m in flow.json()["months"]}
    assert float(months[LAST]["actual_in"]) == 10120
    assert float(months[NOW]["actual_in"]) == 0


async def test_paid_in_advance(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    r = await _advance(client, own, b, amount="900", kind="expense")
    assert r.status_code == 201, r.text
    orig = r.json()
    accounts = await _accounts(client, own)
    advance = next(ln["account_id"] for ln in orig["lines"] if ln["account_id"] != b["cash"])
    assert accounts[advance]["name"] == "Paid in advance" and accounts[advance]["type"] == "asset"
    clearing = await _get(client, own, orig["advance_entry_id"])
    assert _amounts(clearing) == sorted([(b["expense"], "debit", 900.0), (advance, "credit", 900.0)])


async def test_draft_makes_the_pair_when_posted(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    r = await _advance(client, own, b, status="draft")
    assert r.status_code == 201, r.text
    draft = r.json()
    assert draft["advance_month"] == NOW and draft["advance_entry_id"] is None
    assert b["income"] in {ln["account_id"] for ln in draft["lines"]}
    posted = (await client.post(f"{API}/transactions/{draft['id']}/post", headers=own)).json()
    assert posted["advance_entry_id"] and b["income"] not in {ln["account_id"] for ln in posted["lines"]}


async def test_correct_turns_a_posted_entry_into_an_advance(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    plain = (await _advance(client, own, b, month=None)).json()
    body = {"project_id": b["project"], "date": f"{LAST}-18", "currency": "USD", "status": "posted", "description": "LLA",
            "advance_month": f"{NOW}-01",
            "lines": [{"account_id": b["cash"], "direction": "debit", "amount": "10120"},
                      {"account_id": b["income"], "direction": "credit", "amount": "10120"}]}
    r = await client.post(f"{API}/transactions/{plain['id']}/correct", json=body, headers=own)
    assert r.status_code == 201, r.text
    assert r.json()["advance_entry_id"]
    # and back: correcting without a month gives one plain entry
    r2 = await client.post(f"{API}/transactions/{r.json()['id']}/correct", json={**body, "advance_month": None}, headers=own)
    assert r2.status_code == 201, r2.text
    assert r2.json()["advance_entry_id"] is None and r2.json()["advance_month"] is None


async def test_foreign_currency_advance_clears_exactly(env):
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.08", f"{LAST}-01")
    r = await _advance(client, own, b, currency="GHS")
    assert r.status_code == 201, r.text
    await add_rate(client, own, "GHS", "USD", "0.05", f"{NOW}-01")
    async with sysdb() as s:
        orig = await s.get(Transaction, uuid.UUID(r.json()["id"]))
        clearing = await s.get(Transaction, uuid.UUID(r.json()["advance_entry_id"]))
        assert orig.project_rate is not None and clearing.project_rate == orig.project_rate


async def test_hidden_parts_follow_the_advance(env):
    client, _, _ = env
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    assert (await client.get(f"{API}/me", headers=own)).status_code == 200
    await set_org_currency(client, own, "USD")
    b = await book(client, own)
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    r = await client.patch(f"{API}/members/ed/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "viewer"}]}, headers=own)
    assert r.status_code == 200, r.text
    split = {"amount": "1000", "split_mode": "absolute", "split_primary": "100"}
    body = {"project_id": b["project"], "date": f"{LAST}-18", "currency": "USD", "status": "posted", "advance_month": f"{NOW}-01",
            "lines": [{"account_id": b["cash"], "direction": "debit", **split}, {"account_id": b["income"], "direction": "credit", **split}]}
    r = await client.post(f"{API}/transactions", json=body, headers=own)
    assert r.status_code == 201, r.text
    clearing_id = r.json()["advance_entry_id"]
    assert {float(ln["amount"]) for ln in (await _get(client, own, clearing_id))["lines"]} == {1000.0}
    seen = await _get(client, ed, clearing_id)
    assert {float(ln["amount"]) for ln in seen["lines"]} == {100.0}
    assert "1000" not in without_ids(seen) and "900" not in without_ids(seen)


async def test_advance_month_must_be_one_of_the_next_12(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    for month in (LAST, shift_period(LAST, 13)):
        r = await _advance(client, own, b, month=month)
        assert r.status_code == 422, (month, r.text)
        assert r.json()["detail"] == "Choose one of the 12 months after this entry's month"
    assert (await _advance(client, own, b, month=shift_period(LAST, 12))).status_code == 201


async def test_only_income_or_spending_entries_can_be_advances(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    r = await post_lines(client, own, b["project"], [(b["codes"]["1110"], "debit", "50"), (b["cash"], "credit", "50")],
                         day=f"{LAST}-18", advance_month=f"{NOW}-01")
    assert r.status_code == 422 and r.json()["detail"] == "Only an entry with an income or spending line can be an advance"


async def test_read_links_the_pair(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig = (await _advance(client, own, b)).json()
    sources = dict(zip([ln["account_id"] for ln in orig["lines"]], orig["advance_source_accounts"]))
    assert sources[b["cash"]] is None
    assert [v for v in sources.values() if v] == [b["income"]]
    listed = (await client.get(f"{API}/transactions", params={"project_id": b["project"]}, headers=own)).json()
    by_id = {t["id"]: t for t in listed}
    assert by_id[orig["advance_entry_id"]]["advance_of_id"] == orig["id"]
    assert by_id[orig["advance_entry_id"]]["advance_of_date"] == f"{LAST}-18"


CLEARING_LOCKED = "This entry comes from an advance; change the entry it came from."


async def _pair(client, own, b, **kw):
    orig = (await _advance(client, own, b, **kw)).json()
    return orig, await _get(client, own, orig["advance_entry_id"])


async def test_voiding_the_advance_voids_both(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b)
    r = await client.post(f"{API}/transactions/{orig['id']}/void", json={"reason": "typed twice"}, headers=own)
    assert r.status_code == 200, r.text
    assert (await _get(client, own, clearing["id"]))["status"] == "void"


async def test_clearing_entry_cannot_be_changed_alone(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    _orig, clearing = await _pair(client, own, b)
    body = {"project_id": b["project"], "date": clearing["date"], "currency": "USD", "status": "posted",
            "lines": [{"account_id": b["cash"], "direction": "debit", "amount": "1"},
                      {"account_id": b["income"], "direction": "credit", "amount": "1"}]}
    for r in (
        await client.post(f"{API}/transactions/{clearing['id']}/void", json={"reason": "x"}, headers=own),
        await client.post(f"{API}/transactions/{clearing['id']}/correct", json=body, headers=own),
        await client.post(f"{API}/transactions/{clearing['id']}/reverse", json={}, headers=own),
    ):
        assert r.status_code == 409 and r.json()["detail"] == CLEARING_LOCKED, r.text
    assert (await _get(client, own, clearing["id"]))["status"] == "posted"


async def test_correcting_the_advance_replaces_both(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b)
    body = {"project_id": b["project"], "date": f"{LAST}-18", "currency": "USD", "status": "posted", "description": "LLA",
            "advance_month": f"{NEXT}-01",
            "lines": [{"account_id": b["cash"], "direction": "debit", "amount": "9000"},
                      {"account_id": b["income"], "direction": "credit", "amount": "9000"}]}
    r = await client.post(f"{API}/transactions/{orig['id']}/correct", json=body, headers=own)
    assert r.status_code == 201, r.text
    assert (await _get(client, own, orig["id"]))["status"] == "void"
    assert (await _get(client, own, clearing["id"]))["status"] == "void"
    new_clearing = await _get(client, own, r.json()["advance_entry_id"])
    assert new_clearing["date"] == f"{NEXT}-01" and {float(ln["amount"]) for ln in new_clearing["lines"]} == {9000.0}


async def test_reversing_the_advance_reverses_both(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b, month=NEXT)
    rev_day = f"{LAST}-25"
    r = await client.post(f"{API}/transactions/{orig['id']}/reverse", json={"date": rev_day}, headers=own)
    assert r.status_code == 201, r.text
    rev = r.json()
    assert rev["date"] == rev_day and rev["reversal_of_id"] == orig["id"]
    assert (await _get(client, own, clearing["id"]))["reversed_by_id"]
    clearing_rev = await _get(client, own, (await _get(client, own, clearing["id"]))["reversed_by_id"])
    assert clearing_rev["date"] == f"{NEXT}-01"  # its own date is later than the chosen one
    assert clearing_rev["advance_of_id"] == rev["id"] and rev["advance_entry_id"] == clearing_rev["id"]
    # the income never lands anywhere: the two months net to nothing
    p = await client.get(f"{API}/plans/{b['project']}", params={"period": NEXT}, headers=own)
    assert float(p.json()["totals"]["income"]["actual"]) == 0


async def test_void_refused_when_the_clearing_month_is_locked(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b)
    r = await client.put(f"{API}/households/current/lock-date", json={"lock_date": f"{NOW}-01"}, headers=own)
    assert r.status_code == 200, r.text
    r = await client.post(f"{API}/transactions/{orig['id']}/void", json={"reason": "x"}, headers=own)
    assert r.status_code in (400, 409, 423), r.text
    assert (await _get(client, own, orig["id"]))["status"] == "posted"
    assert (await _get(client, own, clearing["id"]))["status"] == "posted"


# --- review fixes ---------------------------------------------------------------------------------


async def test_an_import_cannot_post_to_the_advance_accounts(env):
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    hid = await _household_id(sysdb)
    async with sysdb() as s, s.begin():
        received = str((await system_accounts.ensure_advance_received(s, hid)).id)
        paid = str((await system_accounts.ensure_advance_paid(s, hid)).id)
    row = {"date": f"{LAST}-05", "amount": "-40", "payee_name": "Shop"}
    for body in (
        {"project_id": b["project"], "source_account_id": b["cash"], "currency": "USD", "rows": [{**row, "account_id": received}]},
        {"project_id": b["project"], "source_account_id": paid, "currency": "USD", "rows": [{**row, "account_id": b["expense"]}]},
    ):
        r = await client.post(f"{API}/transactions/import/confirm", json=body, headers=own)
        assert r.status_code == 400, r.text
        assert "advance" in r.json()["detail"]


async def test_advance_accounts_take_no_sub_accounts_or_fixed_currency(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig = (await _advance(client, own, b)).json()
    advance = next(ln["account_id"] for ln in orig["lines"] if ln["account_id"] != b["cash"])
    r = await client.post(f"{API}/accounts", json={"name": "Sub", "parent_account_id": advance}, headers=own)
    assert r.status_code == 400, r.text
    r = await client.patch(f"{API}/accounts/{advance}", json={"currency": "GBP"}, headers=own)
    assert r.status_code == 400, r.text


async def test_correcting_an_advance_with_a_reconciled_clearing_entry_is_refused(env):
    from sqlalchemy import text
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b)
    advance = next(ln["account_id"] for ln in clearing["lines"] if ln["account_id"] != b["income"])
    hid = await _household_id(sysdb)
    async with sysdb() as s, s.begin():
        rec = uuid.uuid4()
        await s.execute(text(
            "INSERT INTO reconciliation (id, household_id, account_id, currency, statement_date, statement_balance, completed_at, created_at, updated_at) "
            "VALUES (:id, :h, :a, 'USD', :d, 0, now(), now(), now())"), {"id": rec, "h": hid, "a": advance, "d": date.fromisoformat(clearing["date"])})
        await s.execute(text("UPDATE transaction_line SET reconciliation_id = :r WHERE transaction_id = :t"), {"r": rec, "t": clearing["id"]})
    body = {"project_id": b["project"], "date": f"{LAST}-18", "currency": "USD", "status": "posted", "description": "LLA",
            "lines": [{"account_id": b["cash"], "direction": "debit", "amount": "10120"},
                      {"account_id": b["income"], "direction": "credit", "amount": "10120"}]}
    r = await client.post(f"{API}/transactions/{orig['id']}/correct", json=body, headers=own)
    assert r.status_code == 409, r.text
    assert (await _get(client, own, clearing["id"]))["status"] == "posted"


async def test_correcting_an_advance_leaves_a_history_row_on_its_clearing_entry(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b)
    body = {"project_id": b["project"], "date": f"{LAST}-18", "currency": "USD", "status": "posted", "description": "LLA",
            "lines": [{"account_id": b["cash"], "direction": "debit", "amount": "10120"},
                      {"account_id": b["income"], "direction": "credit", "amount": "10120"}]}
    assert (await client.post(f"{API}/transactions/{orig['id']}/correct", json=body, headers=own)).status_code == 201
    history = (await client.get(f"{API}/transactions/{clearing['id']}/history", headers=own)).json()
    assert any(h["action"] == "txn.correct" for h in history), history


async def test_only_one_live_clearing_entry_per_advance(env):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    orig, clearing = await _pair(client, own, b)
    async with sysdb() as s:
        with pytest.raises(IntegrityError):
            async with s.begin():
                await s.execute(text(
                    "INSERT INTO transaction (id, household_id, project_id, date, currency, status, advance_of_id, is_opening, created_at, updated_at) "
                    "SELECT gen_random_uuid(), household_id, project_id, date, currency, status, advance_of_id, false, now(), now() "
                    "FROM transaction WHERE id = :c"), {"c": clearing["id"]})


async def test_posting_a_draft_twice_at_once_makes_one_clearing_entry(env):
    import asyncio
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    draft = (await _advance(client, own, b, status="draft")).json()
    await asyncio.gather(*(client.post(f"{API}/transactions/{draft['id']}/post", headers=own) for _ in range(3)))
    async with sysdb() as s:
        live = (await s.execute(select(Transaction).where(
            Transaction.advance_of_id == uuid.UUID(draft["id"]), Transaction.status != "void"))).scalars().all()
    assert len(live) == 1
