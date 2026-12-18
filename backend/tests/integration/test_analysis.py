"""Net worth over time, spending/income analysis (acceptance 10 and design 8.5-8.6)."""

from decimal import Decimal

from sqlalchemy import event
from sqlalchemy.engine import Engine

from tests.integration.helpers import add_rate, book, make_org, post_lines, post_txn
from tests.integration.test_statements import ok, report, value

D = Decimal


async def _queries(call) -> int:
    seen: list[str] = []

    def count(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", count)
    try:
        await call()
    finally:
        event.remove(Engine, "before_cursor_execute", count)
    return len(seen)


async def _book(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own)
    await add_rate(client, own, "GHS", "USD", "0.1", "2025-01-01")
    return own, b


async def test_net_worth_uses_a_fixed_number_of_queries(env):
    client, _, _ = env
    own, b = await _book(client)
    for month in range(1, 13):
        await ok(post_txn(client, own, b, "1", currency="GHS", day=f"2025-{month:02d}-10"))
    short = await _queries(lambda: report(client, own, "net-worth", date_from="2025-01-01",
                                          date_to="2025-01-31"))
    year = await _queries(lambda: report(client, own, "net-worth", date_from="2025-01-01",
                                         date_to="2025-12-31"))
    assert short == year, (short, year)


async def test_net_worth_series_and_change_table(env):
    client, _, _ = env
    own, b = await _book(client)
    await ok(post_lines(client, own, b["project"],
                        [(b["cash"], "debit", "100"), (b["income"], "credit", "100")], day="2025-03-02"))
    await ok(post_txn(client, own, b, "40", day="2025-03-04", credit=b["card"]))
    rep = await report(client, own, "net-worth", date_from="2025-03-01", date_to="2025-03-05")
    points = rep["series"][0]["points"]
    assert [p["date"] for p in points][0::4] == ["2025-03-01", "2025-03-05"]
    assert [D(p["net_worth"]) for p in points] == [0, 100, 100, 60, 60]
    assert value(rep, "net_worth", "total:start") == 0
    assert value(rep, "net_worth", "total:end") == 60
    assert value(rep, "net_worth", "total:change") == 60
    assert value(rep, "total:liability", "total:end") == 40


async def test_analysis_groupings_agree_with_profit_and_loss(env):
    client, _, _ = env
    own, b = await _book(client)
    payee = (await client.post("/api/v1/payees", json={"name": "Grocer"}, headers=own))
    assert payee.status_code in (200, 201), payee.text
    await ok(post_lines(client, own, b["project"],
                        [(b["expense"], "debit", "30"), (b["cash"], "credit", "30")],
                        day="2025-03-02", payee_id=payee.json()["id"]))
    await ok(post_lines(client, own, b["project"],
                        [(b["expense"], "debit", "20"), (b["cash"], "credit", "20")],
                        day="2025-04-02", counterparty="Corner shop"))
    await ok(post_txn(client, own, b, "50", day="2025-04-03"))
    expected = value(await report(client, own, "profit-loss"), "total:expense")
    assert expected == 100
    for group_by in ("category", "payee", "project", "month"):
        rep = await report(client, own, "analysis", group_by=group_by)
        assert value(rep, "total:expense") == expected, group_by
    by_payee = await report(client, own, "analysis", group_by="payee")
    assert [r["label"] for r in by_payee["rows"]] == ["No payee", "Grocer", "Corner shop", "Total"]
    shares = [D(v) for v in by_payee["shares"].values()]
    assert sum(shares) == 100
    monthly = [(m["month"], D(m["amount"])) for m in by_payee["monthly"]]
    assert monthly[0] == ("2025-03", D("30")) and monthly[1] == ("2025-04", D("70"))
    assert all(amount == 0 for _month, amount in monthly[2:])  # quiet months stay on the trend


async def test_net_worth_by_project_keeps_each_project_in_its_currency(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    gh = await book(client, own, "Ghana", "GHS")
    ae = await book(client, own, "UAE", "AED")
    await add_rate(client, own, "GHS", "INR", "7", "2025-01-01")
    await add_rate(client, own, "AED", "INR", "20", "2025-01-01")
    for b, cur, amount in ((gh, "GHS", "100"), (ae, "AED", "10")):
        await ok(post_lines(client, own, b["project"],
                            [(b["cash"], "debit", amount), (b["income"], "credit", amount)],
                            currency=cur, day="2025-03-02"))
    rep = await report(client, own, "net-worth", date_from="2025-03-01", date_to="2025-03-05",
                       columns="project")
    assert rep["currency"] == "INR"
    # each project in its own currency; the total converted (100 GHS at 7 + 10 AED at 20)
    assert value(rep, "net_worth", f"{gh['project']}:end") == 100
    assert value(rep, "net_worth", f"{ae['project']}:end") == 10
    assert value(rep, "net_worth", "total:end") == 900
    assert [s["currency"] for s in rep["series"]] == ["GHS", "AED", "INR"]
    assert [s["key"] for s in rep["series"]] == [gh["project"], ae["project"], "total"]
    # without project columns the report is unchanged: one total
    one = await report(client, own, "net-worth", date_from="2025-03-01", date_to="2025-03-05")
    assert value(one, "net_worth", "total:end") == 900
    assert [s["key"] for s in one["series"]] == ["total"]
