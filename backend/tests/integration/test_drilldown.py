"""Acceptance check 11: the entries behind a figure add up to it."""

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
from tests.integration.test_statements import ok, report, three_currency_books, value

D = Decimal


async def entries(client, headers, rep, key, column="total", expect=200, **extra):
    """Follow the drill link of one cell."""
    index = [c["key"] for c in rep["columns"]].index(column)
    row = next(r for r in rep["rows"] if r["key"] == key)
    ref = {k: v for k, v in row["drill"][index].items() if v is not None}
    params = {**ref, "currency_view": rep["currency_view"], **extra}
    r = await client.get(f"{API}/reports/entries", params=params, headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def close(a, b) -> bool:
    return abs(D(a) - D(b)) <= D("0.01")


async def test_every_kind_of_cell_adds_up(env):
    client, _, _ = env
    own, _, a, b = await three_currency_books(client)
    codes = a["codes"]
    pl = await report(client, own, "profit-loss")
    bs = await report(client, own, "balance-sheet")
    cf = await report(client, own, "cash-flow-statement")
    by_payee = await report(client, own, "analysis", group_by="payee")
    tb = await report(client, own, "trial-balance")
    cases = [
        (pl, f"expense:{codes['5300']}", "total"),       # account row
        (pl, f"expense:{codes['5000']}", "total"),       # heading over three currencies
        (pl, "total:income", "total"),                   # section total
        (bs, f"asset:{codes['1100']}", "total"),         # closing rate
        (bs, "total:liability", "total"),
        (cf, "total:expense", "total:out"),              # cash flow, one side
        (cf, f"income:{codes['4100']}", "total:net"),
        (by_payee, "payee:none", "total"),
        (tb, f"account:{codes['1120']}", "total:debit"),
    ]
    for rep, key, column in cases:
        figure = value(rep, key, column)
        found = await entries(client, own, rep, key, column)
        assert found["complete"] and found["total_entries"] > 0, key
        assert close(abs(D(found["total"])), abs(figure)), (key, found["total"], figure)
    paged = await entries(client, own, pl, "total:income", limit=1)
    assert len(paged["entries"]) == 1 and paged["total_entries"] == 2
    assert close(paged["total"], value(pl, "total:income"))
    assert sorted(s["currency"] for s in paged["subtotals"]) == ["AED", "GHS"]


async def test_entered_view_column_drills_to_that_currency_only(env):
    client, _, _ = env
    own, _, _, _ = await three_currency_books(client)
    pl = await report(client, own, "profit-loss", currency_view="entered")
    found = await entries(client, own, pl, "total:expense", "USD")
    assert [e["currency"] for e in found["entries"]] == ["USD"]
    assert D(found["total"]) == 3


async def test_surplus_and_exchange_difference(env):
    client, _, _ = env
    own, _, _, _ = await three_currency_books(client)
    bs = await report(client, own, "balance-sheet")
    r = await client.get(
        f"{API}/reports/exchange-difference", params={"date_to": "2026-12-31"}, headers=own
    )
    assert r.status_code == 200, r.text
    detail = r.json()
    assert close(detail["total"], value(bs, "fx_difference"))
    assert close(sum(D(x["difference"]) for x in detail["rows"]), detail["total"])


async def test_restricted_member_sees_primary_amounts_and_no_balances(env):
    client, _, _ = env
    own, org = await make_org(client, currency="USD")
    b = await book(client, own)
    split = {"split_mode": "absolute", "split_primary": "300"}
    await ok(client.post(f"{API}/transactions", headers=own, json={
        "project_id": b["project"], "date": "2026-03-05", "currency": "USD", "status": "posted",
        "lines": [
            {"account_id": b["expense"], "direction": "debit", "amount": "500", **split},
            {"account_id": b["cash"], "direction": "credit", "amount": "500", **split},
        ],
    }))
    admin = auth(signed("adm", org_id=org, org_role="admin", permissions=("transaction.create",)))
    pl = await report(client, admin, "profit-loss")
    found = await entries(client, admin, pl, "total:expense")
    assert found["restricted"] and D(found["total"]) == 300
    # Only the amount fields: ids are random and may contain "500".
    money = ("primary", "secondary", "amount", "converted_primary", "converted_secondary", "converted")
    shown = [row[k] for row in found["entries"] + found["subtotals"] for k in money if row.get(k) is not None]
    assert shown and all(D(v) != 500 for v in shown)
    full = await report(client, own, "profit-loss")

    editor = auth(signed("ed", org_id=org, org_role="editor", permissions=("report.view",)))
    await client.get(f"{API}/me", headers=editor)
    bs = await report(client, own, "balance-sheet")
    await entries(client, editor, bs, "total:asset", expect=403)
    nothing = await entries(client, editor, full, "total:expense")
    assert nothing["entries"] == []


async def test_contra_asset_reduces_total_assets(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    contra = await make_account(client, own, "Depreciation", "asset", normal_balance="credit")
    await ok(post_lines(client, own, b["project"],
                        [(b["cash"], "debit", "100"), (b["income"], "credit", "100")]))
    await ok(post_txn(client, own, b, "30", debit=b["expense"], credit=contra["id"]))
    bs = await report(client, own, "balance-sheet")
    assert value(bs, f"asset:{contra['id']}") == -30
    assert value(bs, "total:asset") == 70 and bs["balanced"] is True
    tb = await report(client, own, "trial-balance")
    assert value(tb, f"account:{contra['id']}", "total:credit") == 30
    assert tb["balanced"] is True
    found = await entries(client, own, bs, "total:asset")
    assert D(found["total"]) == 70


async def test_missing_rate_lists_no_entries(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2026-01-01")
    await ok(post_txn(client, own, b, "10", currency="GHS"))
    r = await client.get(
        f"{API}/reports/entries",
        params={"date_to": "2026-12-31", "account_type": "expense", "currency_view": "other",
                "currency": "INR"},
        headers=own,
    )
    body = r.json()
    assert body["complete"] is False and body["entries"] == [] and body["total"] is None
    assert body["missing_rates"][0]["to_currency"] == "INR"


async def test_entered_view_single_currency_total_uses_its_places(env):
    """As entered, one currency: the grand total is rounded like that currency (KWD, 3 places)."""
    client, _, _ = env
    own, _ = await make_org(client, currency="KWD")
    b = await book(client, own, "Kuwait", "KWD")
    await post_txn(client, own, b, "1.2345", currency="KWD", date="2026-03-05")
    # no column currency named: the one currency found decides the places
    r = await client.get(f"{API}/reports/entries", headers=own, params={
        "date_to": "2026-12-31", "account_type": "expense", "currency_view": "entered"})
    assert r.status_code == 200, r.text
    found = r.json()
    assert [s["currency"] for s in found["subtotals"]] == ["KWD"]
    sub = found["subtotals"][0]
    assert D(found["total_primary"]) == D(sub["primary"]) == D("1.235")
    assert D(found["total"]) == D(sub["amount"]) == D("1.235")


async def test_project_view_over_projects_in_different_currencies_has_no_grand_total(env):
    """Each project in its own currency: GHS and AED figures are never added into one total."""
    client, _, _ = env
    own, _, a, b = await three_currency_books(client)
    r = await client.get(f"{API}/reports/entries", headers=own, params={
        "date_to": "2026-12-31", "account_type": "expense", "currency_view": "project"})
    assert r.status_code == 200, r.text
    found = r.json()
    assert found["total_entries"] == 3
    assert found["total"] is None and found["total_primary"] is None and found["total_secondary"] is None
    shown = {(e["project_id"], e["currency"]): D(e["converted"]) for e in found["entries"]}
    assert shown[(a["project"], "USD")] == 30  # 3 USD at 10, in the project's GHS
    assert shown[(b["project"], "AED")] == 40


async def test_project_view_over_projects_sharing_a_currency_totals_in_its_places(env):
    """Two projects both in KWD: the grand total is there, to KWD's 3 places."""
    client, _, _ = env
    own, _ = await make_org(client, currency="KWD")
    one = await book(client, own, "Kuwait", "KWD")
    two = await book(client, own, "Salmiya", "KWD")
    await post_txn(client, own, one, "1.2345", currency="KWD", date="2026-03-05")
    await post_txn(client, own, two, "2.0004", currency="KWD", date="2026-03-06")
    r = await client.get(f"{API}/reports/entries", headers=own, params={
        "date_to": "2026-12-31", "account_type": "expense", "currency_view": "project"})
    assert r.status_code == 200, r.text
    found = r.json()
    assert D(found["total"]) == D("3.235") and D(found["total_primary"]) == D("3.235")
