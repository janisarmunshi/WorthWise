"""Regressions found by the whole-branch review."""

import csv
import io
from decimal import Decimal

from tests.integration.helpers import API, add_rate, book, make_org, post_lines, post_txn
from tests.integration.test_statements import ok, report, value

D = Decimal


async def _usd(client):
    own, _ = await make_org(client, currency="USD")
    return own, await book(client, own, "Home", "USD")


async def test_drill_into_one_project_column_names_its_currency(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    a = await book(client, own, "Alpha", "GHS")
    await book(client, own, "Beta", "JPY")
    await add_rate(client, own, "USD", "GHS", "10", "2026-01-01")
    await ok(post_txn(client, own, a, "3", currency="USD"))
    for path, extra in (("entries", {"account_type": "expense"}), ("exchange-difference", {})):
        r = await client.get(
            f"{API}/reports/{path}", headers=own,
            params={"date_to": "2026-12-31", "currency_view": "project", "project_id": a["project"],
                    **extra},
        )
        assert r.status_code == 200, r.text
        assert r.json()["currency"] == "GHS", path


async def test_net_worth_change_includes_the_first_day(env):
    client, _, _ = env
    own, b = await _usd(client)
    await ok(post_lines(client, own, b["project"],
                        [(b["cash"], "debit", "100"), (b["income"], "credit", "100")],
                        day="2026-03-01"))
    rep = await report(client, own, "net-worth", date_from="2026-03-01", date_to="2026-03-31")
    assert value(rep, "net_worth", "total:start") == 0
    assert value(rep, "net_worth", "total:change") == 100
    assert rep["series"][0]["points"][0]["date"] == "2026-03-01"
    everything = await report(client, own, "net-worth", date_to="2026-03-31")
    assert value(everything, "net_worth", "total:change") == 100


async def test_rate_outside_the_column_precision_is_refused(env):
    client, _, _ = env
    own, _ = await _usd(client)
    for rate in ("0.00000000001", "100000000000"):
        r = await client.post(
            f"{API}/exchange-rates", headers=own,
            json={"base_currency": "GHS", "quote_currency": "USD", "rate": rate,
                  "as_of_date": "2026-01-01"},
        )
        assert r.status_code == 422, (rate, r.text)


async def test_entered_view_with_zero_rows_and_nothing_in_the_period(env):
    client, _, _ = env
    own, b = await _usd(client)
    await ok(post_txn(client, own, b, "5", day="2026-01-05"))
    for group_by in ("payee", "project", "month", "category"):
        rep = await report(
            client, own, "analysis", date_from="2026-03-01", date_to="2026-03-31",
            currency_view="entered", group_by=group_by, show_zero=True,
        )
        assert rep["columns"] == [], group_by


async def test_analysis_by_month_has_no_comparison(env):
    client, _, _ = env
    own, b = await _usd(client)
    await ok(post_txn(client, own, b, "5", day="2026-03-05"))
    rep = await report(client, own, "analysis", date_from="2026-03-01", date_to="2026-03-31",
                       compare="previous", group_by="month")
    assert [c["kind"] for c in rep["columns"]] == ["total"]


async def test_no_project_until_the_organisation_has_a_currency(env):
    client, _, _ = env
    own, _ = await make_org(client, currency=None)
    r = await client.post(
        f"{API}/projects", json={"name": "P", "base_currency": "GHS"}, headers=own
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "choose the organisation's currency first"


async def test_malformed_payee_key_is_a_422(env):
    client, _, _ = env
    own, _ = await _usd(client)
    for key in ("p:abc", "x:1"):
        r = await client.get(
            f"{API}/reports/entries", headers=own,
            params={"date_to": "2026-12-31", "account_type": "expense", "payee_key": key},
        )
        assert r.status_code == 422, (key, r.text)


async def test_analysis_exports_say_what_they_are(env):
    client, _, _ = env
    own, b = await _usd(client)
    await ok(post_txn(client, own, b, "5"))
    seen = set()
    for kind, title in (("expense", "Spending analysis"), ("income", "Income analysis")):
        r = await client.get(
            f"{API}/reports/analysis", headers=own,
            params={"date_to": "2026-12-31", "format": "csv", "kind": kind, "group_by": "payee"},
        )
        header = {row[0]: row[1] for row in csv.reader(io.StringIO(r.text)) if len(row) == 2}
        assert header["Report"] == title and header["Grouped by"] == "payee"
        seen.add(r.headers["content-disposition"])
    assert len(seen) == 2
