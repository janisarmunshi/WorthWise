"""Money lent: entries post to the books, the register shows what is owed and overdue."""

from datetime import date
from decimal import Decimal

from app.api.v1 import lendings as lendings_api
from tests.integration.helpers import API, book, make_org

D = Decimal


async def _setup(client, monkeypatch, today=date(2026, 12, 14)):
    monkeypatch.setattr(lendings_api, "_today", lambda: today)
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    return own, b


async def _lend(client, own, b, **body):
    base = {"person": "Ravi", "project_id": b["project"], "currency": "USD", "lent_on": "2026-06-01", "amount": "1000", "pay_account_id": b["cash"]}
    r = await client.post(f"{API}/lendings", json=base | body, headers=own)
    assert r.status_code == 201, r.text
    return r.json()


async def _entry(client, own, lid, **body):
    return await client.post(f"{API}/lendings/{lid}/entries", json=body, headers=own)


async def _balances(client, own):
    return {a["name"]: D(a["current_balance"]) for a in (await client.get(f"{API}/accounts", headers=own)).json()}


async def test_lend_repay_with_interest_and_write_off(env, monkeypatch):
    client, _, _ = env
    own, b = await _setup(client, monkeypatch)
    ln = await _lend(client, own, b, due_on="2026-12-01", interest_rate="6")
    assert D(ln["outstanding"]) == 1000 and ln["overdue"] is True  # due 1 Dec, still owed on 14 Dec
    assert (await _balances(client, own))["Loan to Ravi"] == D("1000.00")

    r = await _entry(client, own, ln["id"], kind="repay", on="2026-12-05", principal="600", interest="30", pay_account_id=b["cash"])
    assert r.status_code == 201, r.text
    d = r.json()
    assert D(d["outstanding"]) == 400 and D(d["interest_received"]) == 30
    bal = await _balances(client, own)
    assert bal["Loan to Ravi"] == D("400.00") and bal["Interest on money lent"] == D("30.00")

    too_much = await _entry(client, own, ln["id"], kind="repay", on="2026-12-06", principal="500", pay_account_id=b["cash"])
    assert too_much.status_code == 422 and "400" in too_much.json()["detail"]
    r = await _entry(client, own, ln["id"], kind="write_off", on="2026-12-10", principal="400")
    d = r.json()
    assert d["closed"] is True and d["overdue"] is False and D(d["written_off"]) == 400
    bal = await _balances(client, own)
    assert bal["Loan to Ravi"] == 0 and bal["Money lent not repaid"] == D("400.00")
    assert [e["kind"] for e in d["entries"]] == ["write_off", "repay", "lend"]


async def test_two_loans_to_one_person_keep_separate_accounts_and_the_register_sorts(env, monkeypatch):
    client, _, _ = env
    own, b = await _setup(client, monkeypatch)
    a = await _lend(client, own, b, due_on="2027-03-01")
    c = await _lend(client, own, b, person="Ravi", amount="50", due_on="2026-11-01")
    assert a["account_id"] != c["account_id"]
    done = await _lend(client, own, b, person="Meena", amount="10")
    await _entry(client, own, done["id"], kind="repay", on="2026-07-01", principal="10", pay_account_id=b["cash"])
    reg = (await client.get(f"{API}/lendings", headers=own)).json()
    assert [(r["person"], r["overdue"], r["closed"]) for r in reg] == [("Ravi", True, False), ("Ravi", False, False), ("Meena", False, True)]
    more = await _entry(client, own, a["id"], kind="lend", on="2026-08-01", principal="250", pay_account_id=b["cash"])
    assert D(more.json()["outstanding"]) == D("1250")


async def test_bad_entries_are_refused(env, monkeypatch):
    client, _, _ = env
    own, b = await _setup(client, monkeypatch)
    ln = await _lend(client, own, b)
    assert (await _entry(client, own, ln["id"], kind="repay", on="2026-07-01", principal="10")).status_code == 422  # no account
    assert (await _entry(client, own, ln["id"], kind="write_off", on="2026-07-01", principal="10", interest="1")).status_code == 422
    assert (await _entry(client, own, ln["id"], kind="repay", on="2026-01-01", principal="10", pay_account_id=b["cash"])).status_code == 422
    r = await client.post(f"{API}/lendings", headers=own, json={"person": "X", "project_id": b["project"], "currency": "USD",
                          "lent_on": "2026-06-01", "amount": "5", "pay_account_id": b["cash"], "due_on": "2026-05-01"})
    assert r.status_code == 422
    r = await client.patch(f"{API}/lendings/{ln['id']}", json={"due_on": "2026-09-30", "notes": "for the car repair"}, headers=own)
    assert r.status_code == 200 and r.json()["due_on"] == "2026-09-30"
