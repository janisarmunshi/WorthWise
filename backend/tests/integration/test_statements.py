"""Acceptance checks 1-9 and 16 of the reports design."""

from decimal import Decimal

from tests.integration.helpers import (
    API,
    add_rate,
    auth,
    book,
    make_account,
    make_org,
    post_lines,
    post_txn,
    signed,
)

D = Decimal
REPORTS = ("trial-balance", "profit-loss", "balance-sheet", "cash-flow-statement")


async def report(client, headers, name, *, date_to="2026-12-31", expect=200, **params):
    params = {"date_to": date_to, **params}
    r = await client.get(f"{API}/reports/{name}", params=params, headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def value(rep, key, column="total"):
    index = [c["key"] for c in rep["columns"]].index(column)
    for row in rep["rows"]:
        if row["key"] == key:
            return None if row["values"][index] is None else D(row["values"][index])
    return D("0")


async def ok(response):
    r = await response
    assert r.status_code == 201, r.text
    return r.json()


async def three_currency_books(client):
    """Organisation in INR; one project in GHS, one in AED; rates that move over time."""
    own, org = await make_org(client, currency="INR")
    a = await book(client, own, "Alpha", "GHS")
    b = await book(client, own, "Beta", "AED")
    for base, quote, rate, day in (
        ("GHS", "INR", "7", "2026-01-01"), ("GHS", "INR", "8", "2026-04-01"),
        ("AED", "INR", "23", "2026-01-01"), ("AED", "INR", "25", "2026-04-01"),
        ("USD", "GHS", "10", "2026-01-01"), ("USD", "INR", "80", "2026-01-01"),
    ):
        await add_rate(client, own, base, quote, rate, day)
    income = lambda bk, amt: [(bk["cash"], "debit", amt), (bk["income"], "credit", amt)]
    await ok(post_lines(client, own, a["project"], income(a, "1000"), currency="GHS", day="2026-03-05"))
    await ok(post_txn(client, own, a, "100", currency="GHS", day="2026-03-06"))
    await ok(post_txn(client, own, a, "3", currency="USD", day="2026-03-07"))
    await ok(post_lines(client, own, b["project"], income(b, "500"), currency="AED", day="2026-04-10"))
    await ok(post_txn(client, own, b, "40", currency="AED", day="2026-04-11", credit=b["card"]))
    return own, org, a, b


async def test_refund_reduces_spending_everywhere(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await ok(post_txn(client, own, b, "100"))
    await ok(post_txn(client, own, b, "30", debit=b["cash"], credit=b["expense"]))
    pl = await report(client, own, "profit-loss")
    assert value(pl, "total:expense") == 70
    spending = await report(client, own, "analysis")
    assert value(spending, "total:expense") == 70
    cal = await client.get(f"{API}/reports/calendar", params={"month": "2026-03"}, headers=own)
    assert D(cal.json()["days"][4]["expense"]) == 70


async def test_trial_balance_balances_across_currencies(env):
    client, _, _ = env
    own, _, _, _ = await three_currency_books(client)
    tb = await report(client, own, "trial-balance")
    assert tb["complete"] and tb["currency"] == "INR" and tb["balanced"] is True
    debit, credit = value(tb, "total", "total:debit"), value(tb, "total", "total:credit")
    assert debit > 0 and abs(debit - credit) <= D("0.01")


async def test_balance_sheet_ties_and_shows_exchange_difference(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "A", "GHS")
    await add_rate(client, own, "GHS", "INR", "7", "2026-01-01")
    await add_rate(client, own, "GHS", "INR", "8", "2026-04-01")
    await ok(post_lines(
        client, own, b["project"], [(b["cash"], "debit", "100"), (b["income"], "credit", "100")],
        currency="GHS", day="2026-03-05",
    ))
    bs = await report(client, own, "balance-sheet", date_to="2026-04-30")
    assert value(bs, "total:asset") == 800
    assert value(bs, "net_worth") == 800
    assert value(bs, "surplus:current") == 700
    assert value(bs, "fx_difference") == 100  # closing 800 less movement value 700
    assert value(bs, "total:equity") == 800 and bs["balanced"] is True


async def test_all_time_net_equals_both_surplus_rows(env):
    client, _, _ = env
    own, _, a, _ = await three_currency_books(client)
    await client.put(f"{API}/households/current/fiscal-year", json={"month": 4}, headers=own)
    pl = await report(client, own, "profit-loss")
    bs = await report(client, own, "balance-sheet")
    assert value(bs, "surplus:earlier") > 0 and value(bs, "surplus:current") > 0
    assert abs(value(pl, "net") - value(bs, "surplus:earlier") - value(bs, "surplus:current")) <= D("0.01")


async def test_cash_flow_reconciles_to_the_balance_sheet(env):
    client, _, _ = env
    own, _, a, _ = await three_currency_books(client)
    bank = await make_account(client, own, "Second bank", parent_account_id=a["codes"]["1100"])
    await ok(post_lines(  # a transfer between cash accounts is not a movement
        client, own, a["project"], [(bank["id"], "debit", "50"), (a["cash"], "credit", "50")],
        currency="GHS", day="2026-04-12",
    ))
    cf = await report(client, own, "cash-flow-statement", date_from="2026-04-01", date_to="2026-04-30")
    opening = value(cf, "cash_opening", "total:net")
    movement = value(cf, "net_movement", "total:net")
    difference = value(cf, "fx_difference", "total:net")
    closing = value(cf, "cash_closing", "total:net")
    assert abs(opening + movement + difference - closing) <= D("0.01")
    assert value(cf, "total:income", "total:in") == D("12500")  # 500 AED at 25
    assert value(cf, "total:expense", "total:in") == 0
    bs = await report(client, own, "balance-sheet", date_to="2026-04-30")
    cash_row = value(bs, f"asset:{a['codes']['1100']}")
    assert abs(cash_row - closing) <= D("0.01")


async def test_side_by_side_projects_keep_their_own_currency(env):
    """Each project's column is in that project's currency; the Total is converted."""
    client, _, _ = env
    own, _, a, b = await three_currency_books(client)
    for name, keys in (("profit-loss", ("total:income", "total:expense", "net")),
                       ("balance-sheet", ("total:asset", "total:liability", "net_worth", "total:equity")),
                       ("trial-balance", ())):
        rep = await report(client, own, name, columns="project")
        # the trial balance splits each column into debit and credit
        currencies = list(dict.fromkeys(c["currency"] for c in rep["columns"]))
        assert currencies == ["GHS", "AED", "INR"], name
        own_currency = await report(client, own, name, currency_view="project")
        single = await report(client, own, name)
        for key in keys:
            for p in (a["project"], b["project"]):
                assert value(rep, key, p) == value(own_currency, key, p), (name, key)
            assert value(rep, key) == value(single, key), (name, key)
    bs = await report(client, own, "balance-sheet", columns="project")
    assert value(bs, "net_worth", b["project"]) == D("460")  # 500 AED in, 40 AED on the card

    nw = await report(client, own, "net-worth", columns="project", date_from="2026-01-01")
    assert [(s["label"], s["currency"]) for s in nw["series"]] == [
        ("Alpha", "GHS"), ("Beta", "AED"), ("Total", "INR")]
    beta = nw["series"][1]["points"][-1]
    assert D(beta["net_worth"]) == D("460")


async def test_missing_rate_shows_no_figures_until_added(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="GHS")
    b = await book(client, own, "A", "GHS")
    await ok(post_txn(client, own, b, "10", currency="GHS", day="2026-03-05"))
    r = await client.put(f"{API}/me/report-currency", json={"currency": "INR"}, headers=own)
    assert r.status_code == 200
    for name in REPORTS:
        rep = await report(client, own, name)
        assert rep["complete"] is False and rep["rows"] == [] and rep["columns"] == [], name
        assert rep["balanced"] is None
        assert {(m["from_currency"], m["to_currency"]) for m in rep["missing_rates"]} == {("GHS", "INR")}
    pl = await report(client, own, "profit-loss")
    assert pl["missing_rates"][0]["on_date"] == "2026-03-05"
    net_worth = await report(client, own, "net-worth")
    assert net_worth["series"] == [] and net_worth["complete"] is False

    entered = await report(client, own, "profit-loss", currency_view="entered")
    assert entered["complete"] and value(entered, "total:expense", "GHS") == 10

    # a closing rate alone is not enough: the movement date still has none
    await add_rate(client, own, "GHS", "INR", "7", "2026-06-01")
    assert (await report(client, own, "balance-sheet"))["complete"] is False
    await add_rate(client, own, "GHS", "INR", "7", "2026-03-01")
    rep = await report(client, own, "balance-sheet")
    assert rep["complete"] and value(rep, "total:asset") == -70


async def test_restricted_member_and_primary_only_see_primary_amounts(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    split = {"split_mode": "absolute", "split_primary": "300"}
    body = {
        "project_id": b["project"], "date": "2026-03-05", "currency": "USD", "status": "posted",
        "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "500", **split},
            {"account_id": b["cash"], "direction": "credit", "amount": "500", **split},
        ],
    }
    await ok(client.post(f"{API}/transactions", json=body, headers=own))
    admin = auth(signed("adm", org_id=org, org_role="admin", permissions=("transaction.create",)))

    for name, key, column in (
        ("trial-balance", "total", "total:debit"), ("profit-loss", "total:expense", "total"),
        ("balance-sheet", "total:asset", "total"), ("cash-flow-statement", "total:expense", "total:out"),
        ("analysis", "total:expense", "total"),
    ):
        full = await report(client, own, name)
        hidden = await report(client, admin, name)
        shown = await report(client, own, name, primary_only=True)
        assert full["restricted"] is False
        assert hidden["restricted"] is True and shown["restricted"] is True
        assert abs(value(full, key, column)) == 500, name
        assert abs(value(hidden, key, column)) == 300, name
        assert value(shown, key, column) == value(hidden, key, column)
        assert hidden["balanced"] is None
        assert "500" not in str([r["values"] for r in hidden["rows"]]), name
    net_worth = await report(client, admin, "net-worth")
    assert D(net_worth["series"][0]["points"][-1]["assets"]) == -300


async def test_balance_reports_need_every_project(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    a = await book(client, own, "A")
    await book(client, own, "B")
    await ok(post_txn(client, own, a, "5"))
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=("report.view",)))
    await client.get(f"{API}/me", headers=ed)
    for name, label in (("trial-balance", "trial balance"), ("balance-sheet", "balance sheet"),
                        ("cash-flow-statement", "cash flow statement"), ("net-worth", "net worth")):
        rep = await report(client, ed, name, expect=403)
        assert rep["detail"] == f"{label} requires access to all projects"
    assert value(await report(client, ed, "profit-loss"), "total:expense") == 0


async def test_currency_views(env):
    client, _, _ = env
    own, org, a, b = await three_currency_books(client)

    entered = await report(client, own, "profit-loss", currency_view="entered", columns="month")
    assert [c["key"] for c in entered["columns"]] == ["AED", "GHS", "USD"]
    assert value(entered, "total:expense", "GHS") == 100
    assert value(entered, "total:expense", "USD") == 3
    assert value(entered, "total:expense", "AED") == 40
    assert entered["currency"] is None

    by_project = await report(client, own, "profit-loss", currency_view="project")
    assert [c["kind"] for c in by_project["columns"]] == ["project", "project"]
    assert [c["currency"] for c in by_project["columns"]] == ["GHS", "AED"]
    assert value(by_project, "total:expense", a["project"]) == 130  # 100 GHS + 3 USD at 10
    assert value(by_project, "total:expense", b["project"]) == 40

    one = await report(client, own, "profit-loss", currency_view="project",
                       project_ids=[a["project"]])
    assert one["currency"] == "GHS" and value(one, "total:expense") == 130

    mine = await report(client, own, "profit-loss")
    assert value(mine, "total:expense") == D("100") * 7 + D("30") * 7 + D("40") * 25

    adm = auth(signed("adm", org_id=org, org_role="admin", permissions=("transaction.view_shadow",)))
    await client.put(f"{API}/me/report-currency", json={"currency": "GHS"}, headers=adm)
    other_member = await report(client, adm, "profit-loss")
    assert other_member["currency"] == "GHS"
    assert value(other_member, "total:expense") != value(mine, "total:expense")


async def test_comparison_columns_and_limit(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await ok(post_txn(client, own, b, "10", day="2026-02-05"))
    await ok(post_txn(client, own, b, "15", day="2026-03-05"))
    pl = await report(client, own, "profit-loss", date_from="2026-03-01", date_to="2026-03-31",
                      compare="previous")
    assert [c["kind"] for c in pl["columns"]] == ["total", "compare", "change", "change_pct"]
    assert value(pl, "total:expense", "compare") == 10
    assert value(pl, "total:expense", "change") == 5
    assert value(pl, "total:expense", "change_pct") == 50
    r = await report(client, own, "profit-loss", date_from="2020-01-01", columns="month", expect=422)
    assert r["detail"] == "more than 24 columns; narrow the period"


async def test_depth_zero_rows_and_directly_posted_headings(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await ok(post_txn(client, own, b, "10"))
    child = await make_account(client, own, "Groceries", parent_account_id=b["expense"])
    await ok(post_txn(client, own, b, "5", debit=child["id"]))
    pl = await report(client, own, "profit-loss")
    labels = [r["label"] for r in pl["rows"] if r["section"] == "expense"]
    assert "(posted directly to Food & Groceries)" in labels and "Groceries" in labels
    assert "Housing" not in labels
    shallow = await report(client, own, "profit-loss", depth=1)
    assert [r["label"] for r in shallow["rows"] if r["section"] == "expense"] == [
        "Expenses", "Total expenses"
    ]
    zeros = await report(client, own, "profit-loss", show_zero=True)
    assert "Housing" in [r["label"] for r in zeros["rows"]]
