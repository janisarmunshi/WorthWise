"""Mixed-currency ledgers (check 25) and budgets in project currency (check 24)."""

import csv
import io
from decimal import Decimal

from tests.integration.helpers import API, add_rate, book, make_org, post_txn
from tests.integration.test_statements import ok

D = Decimal


async def _setup(client):
    own, _ = await make_org(client, currency="USD")
    b = await book(client, own, "Home", "GHS")
    await add_rate(client, own, "USD", "GHS", "10", "2026-01-01")
    await ok(post_txn(client, own, b, "100", currency="GHS", day="2026-03-05"))
    return own, b


async def _ledger(client, headers, account, **params):
    return await client.get(f"{API}/accounts/{account}/ledger", params=params, headers=headers)


async def test_single_currency_ledger_keeps_totals(env):
    client, _, _ = env
    own, b = await _setup(client)
    body = (await _ledger(client, own, b["cash"])).json()
    assert body["mixed_currencies"] is False and body["currency"] == "GHS"
    assert D(body["closing_balance"]) == -100
    assert body["entries"][0]["currency"] == "GHS"


async def test_mixed_ledger_hides_running_balance_and_totals(env):
    client, _, _ = env
    own, b = await _setup(client)
    await ok(post_txn(client, own, b, "3", currency="USD", day="2026-03-06"))
    body = (await _ledger(client, own, b["cash"])).json()
    assert body["mixed_currencies"] is True and body["currency"] is None
    for key in ("opening_balance", "closing_balance", "total_debit", "total_credit"):
        assert body[key] is None, key
    assert [e["balance"] for e in body["entries"]] == [None, None]
    assert [e["currency"] for e in body["entries"]] == ["GHS", "USD"]
    # an earlier entry in another currency still makes the running balance meaningless
    later = (await _ledger(client, own, b["cash"], date_from="2026-03-06")).json()
    assert later["mixed_currencies"] is True and later["opening_balance"] is None
    rows = list(csv.reader(io.StringIO((await _ledger(client, own, b["cash"], format="csv")).text)))
    assert rows[0][-2:] == ["Balance", "Currency"]
    assert [r[-2:] for r in rows[1:]] == [["", "GHS"], ["", "USD"]]


async def _budget(client, headers, **body):
    r = await client.post(
        f"{API}/budgets", headers=headers,
        json={"name": "B", "period": "2026-03", "limit_amount": "150", **body},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_budget_is_in_project_currency_and_converts_spending(env):
    client, _, _ = env
    own, b = await _setup(client)
    await ok(post_txn(client, own, b, "7", currency="USD", day="2026-03-06"))
    budget = await _budget(client, own, project_id=b["project"], currency="USD")
    assert budget["currency"] == "GHS"
    assert D(budget["spent"]) == 170 and budget["is_over_budget"] is True
    assert budget["missing_rates"] == []


async def test_budget_without_a_project_uses_the_organisation_currency(env):
    client, _, _ = env
    own, _b = await _setup(client)  # 100 GHS spent, 10 GHS to the USD
    other = await book(client, own, "Away", "USD")
    await ok(post_txn(client, own, other, "7", currency="USD"))
    budget = await _budget(client, own)
    assert budget["currency"] == "USD" and D(budget["spent"]) == 17


async def test_budget_reports_the_rate_it_needs(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="INR")
    b = await book(client, own, "Home", "GHS")
    await ok(post_txn(client, own, b, "50", currency="GHS"))
    budget = await _budget(client, own)
    assert budget["spent"] is None and budget["is_over_budget"] is False
    assert [(m["from_currency"], m["to_currency"]) for m in budget["missing_rates"]] == [
        ("GHS", "INR")
    ]
