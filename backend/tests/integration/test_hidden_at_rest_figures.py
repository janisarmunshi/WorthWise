"""Totals, ledgers, searches and checks add the decrypted hidden parts exactly where the caller may
see them, and nowhere else.

One organisation (INR), seeded through the API:

* E1, project A, 03-01: bank 100 (70 + 30 hidden) / income 100 (70 + 30), split on both sides.
* E2, project A, 03-02: bank 50 (20 + 30 hidden) / income 50 (20 + 30), split on both sides.
* E3, project B, 03-03: bank 200 (150 + 50 hidden) / income 200 (150 + 50).
* E4, project A, 03-04: expense 10 / bank 10, plain. E5, project B, 03-05: expense 5 / bank 5.

E1 and E3 are marked as opening entries. Callers: the owner (full everywhere), a restricted caller
(an admin without the shadow right: no hidden parts anywhere) and a mixed member (full in A,
visible only in B).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.models.account import Account
from app.services.balances import (
    BalanceView,
    compute_account_activity,
    compute_account_balances,
    compute_balances_by_currency,
    compute_opening_amounts,
)
from app.services.hidden_amounts import attach_key
from app.services.ledger_view import account_ledger
from app.services.reporting.query import ledger_rows
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency, signed
from tests.integration.test_nominees import _open_nominee, mails  # noqa: F401  (fixture)
from tests.integration.test_statements import report, value

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

D = Decimal
MEMBER_PERMS = ["transaction.create", "report.view", "transaction.view_shadow"]

# hand-computed figures per caller
BANK = {"owner": D(335), "restricted": D(225), "mixed": D(285)}
INCOME = {"owner": D(350), "restricted": D(240), "mixed": D(300)}
EXPENSE = D(15)
OPENING_BANK = {"owner": D(300), "restricted": D(220), "mixed": D(250)}  # E1 + E3
OPENING_INCOME = OPENING_BANK


def _line(account, direction, amount, primary=None):
    out = {"account_id": account, "direction": direction, "amount": amount}
    if primary is not None:
        out |= {"split_mode": "absolute", "split_primary": primary}
    return out


async def _post(client, headers, project, day, lines):
    r = await client.post(f"{API}/transactions", headers=headers, json={
        "project_id": project, "date": day, "currency": "INR", "status": "posted", "lines": lines,
    })
    assert r.status_code == 201, r.text
    return r.json()


async def _world(client, sysdb):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=own)).json()["id"]
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=own)).json()["id"]
    codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=own)).json()}
    bank, income, expense = codes["1120"], codes["4100"], codes["5300"]

    e1 = await _post(client, own, a, "2026-03-01", [
        _line(bank, "debit", "100", "70"), _line(income, "credit", "100", "70")])
    e2 = await _post(client, own, a, "2026-03-02", [
        _line(bank, "debit", "50", "20"), _line(income, "credit", "50", "20")])
    e3 = await _post(client, own, b, "2026-03-03", [
        _line(bank, "debit", "200", "150"), _line(income, "credit", "200", "150")])
    e4 = await _post(client, own, a, "2026-03-04", [
        _line(expense, "debit", "10"), _line(bank, "credit", "10")])
    e5 = await _post(client, own, b, "2026-03-05", [
        _line(expense, "debit", "5"), _line(bank, "credit", "5")])
    async with sysdb() as s:
        await s.execute(
            text('UPDATE "transaction" SET is_opening = true WHERE id IN (:x, :y)'),
            {"x": e1["id"], "y": e3["id"]},
        )
        household_id = (
            await s.execute(
                text('SELECT household_id FROM "transaction" WHERE id = :x'), {"x": e1["id"]}
            )
        ).scalar_one()
        await s.commit()

    # an admin without transaction.view_shadow: every project, primary amounts only
    rm = auth(signed("rm", org_id=org, org_role="admin",
                     permissions=["transaction.create", "report.view"]))
    mx = auth(signed("mx", org_id=org, org_role="editor", permissions=MEMBER_PERMS))
    for h in (rm, mx):
        assert (await client.get(f"{API}/me", headers=h)).status_code == 200
    r = await client.patch(f"{API}/members/mx/access", headers=own, json={
        "can_view_shadow": True,
        "project_access": [{"project_id": a, "access_level": "viewer"},
                           {"project_id": b, "access_level": "viewer", "can_view_shadow": False}]})
    assert r.status_code == 200, r.text

    a_id, b_id = uuid.UUID(a), uuid.UUID(b)
    return {
        "own": own, "rm": rm, "mx": mx, "a": a, "b": b, "bank": bank, "income": income,
        "expense": expense, "e1": e1, "e2": e2, "e3": e3, "e4": e4, "e5": e5,
        "household_id": household_id, "org": org,
        "callers": {"owner": own, "restricted": rm, "mixed": mx},
        "views": {
            "owner": None,
            "restricted": BalanceView(frozenset({a_id, b_id}), frozenset()),
            "mixed": BalanceView(frozenset({a_id, b_id}), frozenset({a_id})),
        },
    }


async def _accounts(client, headers):
    r = await client.get(f"{API}/accounts", headers=headers)
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()}


async def _ledger(client, headers, account, **params):
    r = await client.get(f"{API}/accounts/{account}/ledger", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_balances_match_today_for_each_caller(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    for who, headers in w["callers"].items():
        acc = await _accounts(client, headers)
        assert D(acc[w["bank"]]["current_balance"]) == BANK[who], who
        assert D(acc[w["income"]]["current_balance"]) == INCOME[who], who
        assert D(acc[w["expense"]]["current_balance"]) == EXPENSE, who
        assert D(acc[w["bank"]]["opening_balance"]) == OPENING_BANK[who], who
        assert D(acc[w["income"]]["opening_balance"]) == OPENING_INCOME[who], who

    # the same figures from every balance shape, called directly
    async with sysdb() as db:
        await attach_key(db, w["household_id"])
        ids = {w["bank"], w["income"], w["expense"]}
        accounts = [
            a for a in (await db.execute(
                select(Account).where(Account.household_id == w["household_id"])
            )).scalars().all()
            if str(a.id) in ids
        ]
        by_id = {str(a.id): a for a in accounts}
        bank = by_id[w["bank"]]
        for who, view in w["views"].items():
            single = await compute_account_balances(
                db, household_id=w["household_id"], accounts=accounts, view=view)
            assert single[bank.id] == BANK[who], who
            by_currency = await compute_balances_by_currency(
                db, household_id=w["household_id"], accounts=accounts, view=view)
            assert by_currency[bank.id] == {"INR": BANK[who]}, who
            activity = await compute_account_activity(
                db, household_id=w["household_id"], accounts=accounts, view=view,
                date_to=date(2026, 3, 2))
            assert activity[bank.id] == {"owner": D(150), "restricted": D(90), "mixed": D(150)}[who]
            opening = await compute_opening_amounts(
                db, household_id=w["household_id"], accounts=accounts, equity_account_id=None,
                view=view)
            assert opening[bank.id] == OPENING_BANK[who], who
            rows = await ledger_rows(
                db, household_id=w["household_id"], view=view,
                project_ids=[uuid.UUID(w["a"]), uuid.UUID(w["b"])])
            assert sum(r.amount for r in rows if r.account_id == bank.id) == BANK[who], who
            data = await account_ledger(
                db, household_id=w["household_id"], account_ids={bank.id}, view=view)
            assert data.closing_balance == BANK[who], who


async def test_reports_match_today_for_each_caller(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    for who, headers in w["callers"].items():
        pl = await report(client, headers, "profit-loss")
        assert value(pl, "total:income") == INCOME[who], who
        assert value(pl, "total:expense") == EXPENSE, who
        if who != "mixed":  # the balance sheet needs every project; the mixed member has two
            bs = await report(client, headers, "balance-sheet")
            assert value(bs, "total:asset") == BANK[who], who

        found = await _drill(client, headers, pl, "total:income")
        assert D(found["total"]) == INCOME[who], who
        amounts = sorted(D(e["amount"]) for e in found["entries"])
        expected = {
            "owner": [D(50), D(100), D(200)],
            "restricted": [D(20), D(70), D(150)],
            "mixed": [D(50), D(100), D(150)],
        }[who]
        assert amounts == expected, who
        assert sum(D(s["amount"]) for s in found["subtotals"]) == INCOME[who], who


async def _drill(client, headers, rep, key, column="total"):
    index = [c["key"] for c in rep["columns"]].index(column)
    row = next(r for r in rep["rows"] if r["key"] == key)
    ref = {k: v for k, v in row["drill"][index].items() if v is not None}
    r = await client.get(
        f"{API}/reports/entries", params={**ref, "currency_view": rep["currency_view"]},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    return r.json()


async def test_mixed_caller_gets_hidden_only_where_allowed(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    acc = await _accounts(client, w["mx"])
    # A in full (100 + 50 - 10), B visible only (150 - 5)
    assert D(acc[w["bank"]]["current_balance"]) == D(140) + D(145)
    ledger = await _ledger(client, w["mx"], w["bank"])
    assert [(D(e["debit"]), D(e["credit"])) for e in ledger["entries"]] == [
        (D(100), D(0)), (D(50), D(0)), (D(150), D(0)), (D(0), D(10)), (D(0), D(5))]
    assert [e["restricted"] for e in ledger["entries"]] == [False, False, True, False, True]
    # no money figure shows the full 200 (ids and dates are left out: a random id can contain "200")
    assert all(D(v or 0) != D(200) for e in ledger["entries"] for k, v in e.items() if k in ("debit", "credit", "balance", "amount"))


async def test_ledger_running_balance_across_pages(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    expected = {
        "owner": (D(100), [D(150), D(350), D(340), D(335)], D(250), D(15)),
        "restricted": (D(70), [D(90), D(240), D(230), D(225)], D(170), D(15)),
        "mixed": (D(100), [D(150), D(300), D(290), D(285)], D(200), D(15)),
    }
    for who, headers in w["callers"].items():
        opening, balances, debit, credit = expected[who]
        params = {"date_from": "2026-03-02", "date_to": "2026-12-31"}
        whole = await _ledger(client, headers, w["bank"], **params)
        assert D(whole["opening_balance"]) == opening, who
        assert [D(e["balance"]) for e in whole["entries"]] == balances, who
        assert D(whole["total_debit"]) == debit and D(whole["total_credit"]) == credit, who
        assert D(whole["closing_balance"]) == balances[-1], who

        one = await _ledger(client, headers, w["bank"], limit=2, offset=0, **params)
        two = await _ledger(client, headers, w["bank"], limit=2, offset=2, **params)
        first = two["entries"][0]
        move = D(first["debit"]) - D(first["credit"])
        assert D(first["balance"]) == D(one["entries"][-1]["balance"]) + move, who
        assert D(two["entries"][-1]["balance"]) == D(whole["closing_balance"]), who
        assert D(two["closing_balance"]) == D(whole["closing_balance"]), who


async def test_reconciliation_cleared_balance_includes_hidden(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own = w["own"]
    r = await client.post(f"{API}/accounts/{w['bank']}/reconciliations", headers=own, json={
        "statement_date": "2026-03-31", "statement_balance": "335", "currency": "INR"})
    assert r.status_code == 201, r.text
    rec = r.json()
    state = (await client.get(f"{API}/accounts/{w['bank']}/reconciliation", headers=own)).json()
    line = next(x for x in state["lines"] if x["transaction_id"] == w["e1"]["id"])
    r = await client.post(f"{API}/reconciliations/{rec['id']}/clear",
                          json={"line_ids": [line["line_id"]]}, headers=own)
    assert r.status_code == 200, r.text
    assert D(r.json()["cleared_balance"]) == 100
    everything = [x["line_id"] for x in state["lines"]]
    r = await client.post(f"{API}/reconciliations/{rec['id']}/clear",
                          json={"line_ids": everything}, headers=own)
    assert D(r.json()["cleared_balance"]) == 335 and r.json()["balanced"] is True


async def _search(client, headers, low, high, **extra):
    params = {k: v for k, v in (("amount_min", low), ("amount_max", high)) if v is not None}
    params |= extra
    r = await client.get(f"{API}/transactions", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return {t["id"] for t in r.json()}


async def test_amount_search_owner_matches_full(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own = w["own"]
    assert await _search(client, own, "100", "100") == {w["e1"]["id"]}
    assert await _search(client, own, "200", "200") == {w["e3"]["id"]}
    assert await _search(client, own, "70", "70") == set()
    assert await _search(client, own, "50", "50") == {w["e2"]["id"]}
    # a minimum alone, and a range spanning several entries
    assert await _search(client, own, "150", None) == {w["e3"]["id"]}
    assert await _search(client, own, "40", "120") == {w["e1"]["id"], w["e2"]["id"]}
    # the mixed member: A in full, B visible only
    mx = w["mx"]
    assert await _search(client, mx, "100", "100") == {w["e1"]["id"]}
    assert await _search(client, mx, "150", "150") == {w["e3"]["id"]}
    assert await _search(client, mx, "200", "200") == set()


async def test_amount_search_restricted_never_matches_hidden(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    rm = w["rm"]
    assert await _search(client, rm, "100", "100") == set()
    assert await _search(client, rm, "70", "70") == {w["e1"]["id"]}
    assert await _search(client, rm, "200", "200") == set()
    assert await _search(client, rm, "150", "150") == {w["e3"]["id"]}
    assert await _search(client, rm, "30", "30") == set()


async def test_import_duplicate_check_uses_full_amount(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    csv = b"Date,Payee,Amount\n2026-03-01,Sale,100\n2026-03-01,Other,70\n"
    r = await client.post(
        f"{API}/transactions/import/preview",
        data={"project_id": w["a"], "source_account_id": w["bank"], "currency": "INR",
              "format": "csv", "date_column": "Date", "payee_column": "Payee",
              "amount_column": "Amount"},
        files={"file": ("s.csv", csv, "text/csv")},
        headers=w["own"],
    )
    assert r.status_code == 200, r.text
    assert [row["duplicate"] for row in r.json()["rows"]] == [True, False]


async def test_csv_export_and_reconciliation_lines_show_full(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own = w["own"]
    r = await client.get(f"{API}/export/transactions.csv", headers=own)
    assert r.status_code == 200, r.text
    rows = [line.split(",") for line in r.text.lstrip("﻿").strip().splitlines()[1:]]
    bank_e1 = next(x for x in rows if x[0] == "2026-03-01" and x[6] == "1120")
    assert D(bank_e1[8]) == 100
    r = await client.post(f"{API}/accounts/{w['bank']}/reconciliations", headers=own, json={
        "statement_date": "2026-03-31", "statement_balance": "335", "currency": "INR"})
    assert r.status_code == 201, r.text
    state = (await client.get(f"{API}/accounts/{w['bank']}/reconciliation", headers=own)).json()
    by_txn = {x["transaction_id"]: D(x["amount"]) for x in state["lines"]}
    assert by_txn[w["e1"]["id"]] == 100 and by_txn[w["e3"]["id"]] == 200
    assert by_txn[w["e2"]["id"]] == 50 and by_txn[w["e4"]["id"]] == -10


async def test_nominee_reads_a_split_entry_in_full(env, mails):  # noqa: F811
    client, sysdb, _ = env
    org = uuid.uuid4()
    owner_perms = ["project.manage", "transaction.create", "account.manage", "report.view",
                   "member.manage", "vault.read", "vault.manage", "transaction.view_shadow"]
    own = auth(signed(f"own-{uuid.uuid4().hex[:6]}", org_id=org, org_role="owner",
                      permissions=owner_perms))
    await set_org_currency(client, own)
    r = await client.post(f"{API}/projects", json={"name": "Home"}, headers=own)
    project = r.json()["id"]
    codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=own)).json()}
    entry = await _post(client, own, project, "2026-03-01", [
        _line(codes["1120"], "debit", "100", "70"), _line(codes["4100"], "credit", "100", "70")])
    nom_sub = f"nom-{uuid.uuid4().hex[:6]}"
    nom = auth(signed(nom_sub, org_id=uuid.uuid4(), org_role="owner", permissions=owner_perms))
    await set_org_currency(client, nom)
    view = await _open_nominee(client, own, nom, nom_sub, mails)

    r = await client.get(f"{API}/transactions/{entry['id']}", headers=view)
    assert r.status_code == 200, r.text
    lines = r.json()["lines"]
    assert {D(x["amount"]) for x in lines} == {D(100)}
    assert {D(x["shadow_amount"]) for x in lines} == {D(30)}
    acc = await _accounts(client, view)
    assert D(acc[codes["1120"]]["current_balance"]) == 100
    assert D(acc[codes["4100"]]["current_balance"]) == 100
    ledger = await _ledger(client, view, codes["1120"])
    assert D(ledger["closing_balance"]) == 100 and D(ledger["entries"][0]["debit"]) == 100
    pl = await report(client, view, "profit-loss")
    assert value(pl, "total:income") == 100


async def test_amount_search_with_an_account_filter(env):
    """The account filter means "the entry has a line on the account", next to the amount range."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own, rm, mx = w["own"], w["rm"], w["mx"]
    # E1's bank line is 100 in full; an account filter on income still finds E1 (a line there)
    assert await _search(client, own, "100", "100", account_id=w["bank"]) == {w["e1"]["id"]}
    assert await _search(client, own, "100", "100", account_id=w["income"]) == {w["e1"]["id"]}
    assert await _search(client, own, "100", "100", account_id=w["expense"]) == set()
    assert await _search(client, own, "200", "200", account_id=w["bank"]) == {w["e3"]["id"]}
    assert await _search(client, own, "150", None, account_id=w["income"]) == {w["e3"]["id"]}
    # restricted: primary amounts only
    assert await _search(client, rm, "100", "100", account_id=w["bank"]) == set()
    assert await _search(client, rm, "70", "70", account_id=w["bank"]) == {w["e1"]["id"]}
    assert await _search(client, rm, "150", "150", account_id=w["income"]) == {w["e3"]["id"]}
    # mixed: A in full, B visible only
    assert await _search(client, mx, "100", "100", account_id=w["bank"]) == {w["e1"]["id"]}
    assert await _search(client, mx, "200", "200", account_id=w["bank"]) == set()
    assert await _search(client, mx, "150", "150", account_id=w["bank"]) == {w["e3"]["id"]}


async def _draft(client, headers, project, lines):
    r = await client.post(f"{API}/transactions", headers=headers, json={
        "project_id": project, "date": "2026-03-10", "currency": "INR", "status": "draft",
        "lines": lines,
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _post_draft(client, headers, txn_id):
    return await client.post(f"{API}/transactions/{txn_id}/post", headers=headers)


async def test_restricted_member_cannot_post_a_split_draft(env):
    """Posting needs the right to see the entry's hidden amounts, balanced or not."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    own, rm = w["own"], w["rm"]
    balanced = await _draft(client, own, w["a"], [
        _line(w["bank"], "debit", "100", "70"), _line(w["income"], "credit", "100", "70")])
    unbalanced = await _draft(client, own, w["a"], [
        _line(w["bank"], "debit", "100", "70"), _line(w["income"], "credit", "90", "60")])
    for txn_id in (balanced, unbalanced):
        r = await _post_draft(client, rm, txn_id)
        assert r.status_code == 403, r.text
        detail = r.json()["detail"]
        assert detail == "locked entries"
        assert not any(figure in detail for figure in ("100", "90", "30"))
        read = await client.get(f"{API}/transactions/{txn_id}", headers=own)
        assert read.json()["status"] == "draft"


async def test_owner_still_posts_a_split_draft(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    txn_id = await _draft(client, w["own"], w["a"], [
        _line(w["bank"], "debit", "100", "70"), _line(w["income"], "credit", "100", "70")])
    r = await _post_draft(client, w["own"], txn_id)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "posted"


async def test_restricted_member_posts_a_plain_draft(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    txn_id = await _draft(client, w["own"], w["a"], [
        _line(w["expense"], "debit", "10"), _line(w["bank"], "credit", "10")])
    r = await _post_draft(client, w["rm"], txn_id)
    assert r.status_code == 200, r.text


async def test_no_entry_rights_keeps_todays_error(env):
    """A viewer who sees only visible amounts gets the entry-rights refusal, not the locked one."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    split = await _draft(client, w["own"], w["b"], [
        _line(w["bank"], "debit", "100", "70"), _line(w["income"], "credit", "100", "70")])
    plain = await _draft(client, w["own"], w["b"], [
        _line(w["expense"], "debit", "10"), _line(w["bank"], "credit", "10")])
    today = await _post_draft(client, w["mx"], plain)
    assert today.status_code in (403, 404), today.text
    r = await _post_draft(client, w["mx"], split)
    assert (r.status_code, r.json()) == (today.status_code, today.json())


async def _preview(client, headers, project, bank, csv, reference=False):
    data = {"project_id": project, "source_account_id": bank, "currency": "INR",
            "format": "csv", "date_column": "Date", "payee_column": "Payee",
            "amount_column": "Amount"}
    if reference:
        data["reference_column"] = "Ref"
    r = await client.post(f"{API}/transactions/import/preview", data=data,
                          files={"file": ("s.csv", csv, "text/csv")}, headers=headers)
    assert r.status_code == 200, r.text
    return [row["duplicate"] for row in r.json()["rows"]]


async def test_import_duplicates_restricted_compares_visible(env):
    """A member without the shadow right matches on visible amounts, never on full ones."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    csv = b"Date,Payee,Amount\n2026-03-01,Sale,100\n2026-03-01,Other,70\n"
    assert await _preview(client, w["rm"], w["a"], w["bank"], csv) == [False, True]


async def test_import_duplicates_mixed_follows_project(env):
    """Full amounts where the importer sees them in full, visible amounts elsewhere."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    r = await client.patch(f"{API}/members/mx/access", headers=w["own"], json={
        "can_view_shadow": True,
        "project_access": [
            {"project_id": w["a"], "access_level": "editor"},
            {"project_id": w["b"], "access_level": "editor", "can_view_shadow": False}]})
    assert r.status_code == 200, r.text
    mx, bank = w["mx"], w["bank"]
    assert await _preview(client, mx, w["a"], bank, b"Date,Payee,Amount\n2026-03-01,x,100\n") \
        == [True]
    csv = b"Date,Payee,Amount\n2026-03-03,y,200\n2026-03-03,z,150\n"
    assert await _preview(client, mx, w["b"], bank, csv) == [False, True]


async def test_import_duplicates_ignore_projects_out_of_reach(env):
    """An entry in a project the importer can't open never flags a row, by bank id or amount."""
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    r = await client.post(f"{API}/transactions", headers=w["own"], json={
        "project_id": w["b"], "date": "2026-03-06", "currency": "INR", "status": "posted",
        "reference_no": "BANK-REF-9",
        "lines": [_line(w["bank"], "debit", "42"), _line(w["income"], "credit", "42")]})
    assert r.status_code == 201, r.text
    pa = auth(signed("pa", org_id=w["org"], org_role="editor", permissions=["transaction.create"]))
    assert (await client.get(f"{API}/me", headers=pa)).status_code == 200
    r = await client.patch(f"{API}/members/pa/access", headers=w["own"], json={
        "project_access": [{"project_id": w["a"], "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    csv = b"Date,Payee,Amount,Ref\n2026-03-06,q,42,BANK-REF-9\n"
    assert await _preview(client, pa, w["a"], w["bank"], csv, reference=True) == [False]
    assert await _preview(client, w["own"], w["a"], w["bank"], csv, reference=True) == [True]
