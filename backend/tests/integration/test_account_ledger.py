"""Account ledger: running balance, date ranges, headings, shadow safety, paging, CSV."""

from __future__ import annotations

import csv
import io
import uuid
from decimal import Decimal

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

EDITOR_PERMS = ["transaction.create", "instrument.manage", "report.view", "transaction.view_shadow"]
CSV_HEADER = [
    "Date", "Project", "Description", "Payee", "Reference", "Account", "Other accounts",
    "Debit", "Credit", "Balance",
]


async def _setup(client):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    ed = auth(signed("ed", org_id=org, org_role="editor", permissions=EDITOR_PERMS))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    assert (await client.get(f"{API}/me", headers=ed)).status_code == 200
    accounts = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=own)).json()}
    return own, ed, project, accounts


def _body(project, acc, amount="100", day="2026-03-01", primary=None, expense="5300"):
    line = {"amount": amount}
    if primary is not None:
        line |= {"split_mode": "absolute", "split_primary": primary}
    return {
        "project_id": project,
        "date": day,
        "currency": "INR",
        "status": "posted",
        "description": "Lunch",
        "lines": [
            {"account_id": acc[expense]["id"], "direction": "debit", **line},
            {"account_id": acc["1110"]["id"], "direction": "credit", **line},
        ],
    }


async def _post(client, headers, body):
    r = await client.post(f"{API}/transactions", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def _opening(client, own, acc, amount="1000", day="2026-01-01"):
    r = await client.patch(
        f"{API}/accounts/{acc['1110']['id']}",
        json={"opening_balance": amount, "opening_as_of": day},
        headers=own,
    )
    assert r.status_code == 200, r.text


async def _ledger(client, headers, account, **params):
    r = await client.get(f"{API}/accounts/{account['id']}/ledger", params=params, headers=headers)
    assert r.status_code == 200, r.text
    return r


async def _chart_balance(client, headers, code):
    accs = {a["code"]: a for a in (await client.get(f"{API}/accounts", headers=headers)).json()}
    return Decimal(accs[code]["current_balance"])


async def test_ledger_running_balance_matches_chart(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    await _opening(client, own, acc)
    for amount, day in (("100", "2026-03-01"), ("200", "2026-03-10"), ("50", "2026-03-20")):
        await _post(client, own, _body(project, acc, amount, day))
    data = (await _ledger(client, own, acc["1110"])).json()
    assert Decimal(data["closing_balance"]) == await _chart_balance(client, own, "1110") == 650
    assert Decimal(data["opening_balance"]) == 0
    assert len(data["entries"]) == 4
    assert data["entries"][0]["is_opening"] is True
    assert [Decimal(e["balance"]) for e in data["entries"]] == [1000, 900, 700, 650]
    assert Decimal(data["entries"][-1]["balance"]) == Decimal(data["closing_balance"])
    assert Decimal(data["total_debit"]) == 1000 and Decimal(data["total_credit"]) == 350
    assert data["entries"][1]["other_accounts"] == "Food & Groceries"  # one other account: its name


async def test_ledger_date_range_opening(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    await _opening(client, own, acc)
    await _post(client, own, _body(project, acc, "100", "2026-03-01"))
    await _post(client, own, _body(project, acc, "200", "2026-03-10"))
    data = (await _ledger(client, own, acc["1110"], date_from="2026-03-05")).json()
    assert Decimal(data["opening_balance"]) == 900
    assert len(data["entries"]) == 1
    assert Decimal(data["entries"][0]["balance"]) == 700
    assert Decimal(data["closing_balance"]) == 700
    data = (await _ledger(client, own, acc["1110"], date_to="2026-03-05")).json()
    assert Decimal(data["closing_balance"]) == 900


async def test_ledger_excludes_void(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    keep = await _post(client, own, _body(project, acc, "100", "2026-03-01"))
    gone = await _post(client, own, _body(project, acc, "70", "2026-03-02"))
    r = await client.post(
        f"{API}/transactions/{gone['id']}/void", json={"reason": "oops"}, headers=own
    )
    assert r.status_code == 200, r.text
    data = (await _ledger(client, own, acc["1110"])).json()
    assert [e["transaction_id"] for e in data["entries"]] == [keep["id"]]
    assert Decimal(data["closing_balance"]) == -100


async def test_ledger_heading_includes_children(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    await _post(client, own, _body(project, acc, "100", "2026-03-01", expense="5300"))
    await _post(client, own, _body(project, acc, "50", "2026-03-02", expense="5400"))
    data = (await _ledger(client, own, acc["5000"])).json()
    assert {e["account_name"] for e in data["entries"]} == {"Food & Groceries", "Transport"}
    assert Decimal(data["total_debit"]) == 150
    assert Decimal(data["closing_balance"]) == 150
    own_only = (await _ledger(client, own, acc["5000"], include_children="false")).json()
    assert own_only["entries"] == []


async def test_ledger_restricted_member_no_shadow_leak(env):
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    await _opening(client, own, acc)
    await _post(client, own, _body(project, acc, "1234.56", "2026-03-01", primary="600"))
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"project_access": [{"project_id": project, "access_level": "viewer"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text

    resp = await _ledger(client, ed, acc["1110"])
    data = resp.json()
    spent = data["entries"][-1]
    assert spent["restricted"] is True
    assert Decimal(spent["credit"]) == 600
    # Every entry in a project the caller sees only primary amounts for is restricted,
    # split or not (the opening entry is in the same project).
    assert all(e["restricted"] for e in data["entries"])
    assert (
        Decimal(data["opening_balance"]) + Decimal(data["total_debit"]) - Decimal(data["total_credit"])
        == Decimal(data["closing_balance"])
    )
    full_closing = (await _ledger(client, own, acc["1110"])).json()["closing_balance"]
    csv_text = (await _ledger(client, ed, acc["1110"], format="csv")).text
    for hidden in ("1234.56", "634.56", "234.56", str(Decimal(full_closing)), "1234.5600"):
        assert hidden not in resp.text
        assert hidden not in csv_text

    # The owner sees the full amount and nothing is flagged restricted.
    full = (await _ledger(client, own, acc["1110"])).json()
    assert Decimal(full["entries"][-1]["credit"]) == Decimal("1234.56")
    assert not any(e["restricted"] for e in full["entries"])


async def test_ledger_project_filter_never_widens_access(env):
    client, _, _ = env
    own, ed, project, acc = await _setup(client)
    other = (await client.post(f"{API}/projects", json={"name": "Q"}, headers=own)).json()["id"]
    await _post(client, own, _body(project, acc, "100"))
    await _post(client, own, _body(other, acc, "70"))
    r = await client.patch(
        f"{API}/members/ed/access",
        json={"can_view_shadow": True, "project_access": [{"project_id": project, "access_level": "viewer"}]},
        headers=own,
    )
    assert r.status_code == 200, r.text
    data = (await _ledger(client, ed, acc["1110"], project_id=[project, other])).json()
    assert [Decimal(e["credit"]) for e in data["entries"]] == [100]
    data = (await _ledger(client, ed, acc["1110"], project_id=other)).json()
    assert data["entries"] == [] and Decimal(data["closing_balance"]) == 0


async def test_ledger_paging_keeps_running_balance(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    for i in range(120):
        await _post(client, own, _body(project, acc, "1", f"2026-03-{1 + i % 28:02d}"))
    p1 = (await _ledger(client, own, acc["1110"], limit=50)).json()
    p2 = (await _ledger(client, own, acc["1110"], limit=50, offset=50)).json()
    assert p1["total_entries"] == p2["total_entries"] == 120
    assert len(p1["entries"]) == len(p2["entries"]) == 50
    last, first = p1["entries"][-1], p2["entries"][0]
    assert Decimal(first["balance"]) == Decimal(last["balance"]) - Decimal(first["credit"])
    assert Decimal(first["balance"]) == -51
    assert p1["closing_balance"] == p2["closing_balance"]


async def test_ledger_csv(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    await _opening(client, own, acc)
    await _post(client, own, _body(project, acc, "100", "2026-03-01"))
    await _post(client, own, _body(project, acc, "200", "2026-03-10"))
    total = (await _ledger(client, own, acc["1110"], limit=1)).json()["total_entries"]
    resp = await _ledger(client, own, acc["1110"], format="csv", limit=1)
    assert resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert rows[0] == CSV_HEADER
    assert len(rows) - 1 == total == 3
    assert rows[-1][9] == "700.0000" or Decimal(rows[-1][9]) == 700


async def test_ledger_other_account_is_404(env):
    client, _, _ = env
    own, _ed, _project, _acc = await _setup(client)
    r = await client.get(f"{API}/accounts/{uuid.uuid4()}/ledger", headers=own)
    assert r.status_code == 404


async def test_ledger_split_label_for_several_other_accounts(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    body = _body(project, acc, "100")
    body["lines"] = [
        {"account_id": acc["5300"]["id"], "direction": "debit", "amount": "60"},
        {"account_id": acc["5400"]["id"], "direction": "debit", "amount": "40"},
        {"account_id": acc["1110"]["id"], "direction": "credit", "amount": "100"},
    ]
    await _post(client, own, body)
    data = (await _ledger(client, own, acc["1110"])).json()
    assert data["entries"][0]["other_accounts"] == "Split"


async def test_ledger_csv_formula_injection_and_money_format(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    body = _body(project, acc, "100.5")
    body["description"] = '=HYPERLINK("http://x","x")'
    body["counterparty"] = "+cmd"
    await _post(client, own, body)
    rows = list(csv.reader(io.StringIO((await _ledger(client, own, acc["1110"], format="csv")).text)))
    assert rows[1][2] == "'" + '=HYPERLINK("http://x","x")'
    assert rows[1][3] == "'+cmd"
    assert rows[1][8] == "100.50" and rows[1][9] == "-100.50"  # negative stays numeric


async def test_ledger_heading_transfer_between_children(env):
    client, _, _ = env
    own, _ed, project, acc = await _setup(client)
    body = _body(project, acc, "30", expense="5300")
    body["lines"][1] = {"account_id": acc["5400"]["id"], "direction": "credit", "amount": "30"}
    await _post(client, own, body)
    await _post(client, own, _body(project, acc, "100", "2026-03-02"))
    data = (await _ledger(client, own, acc["5000"])).json()
    assert len([e for e in data["entries"] if e["transaction_id"] == data["entries"][0]["transaction_id"]]) == 2
    assert Decimal(data["total_entries"]) == 3
    assert Decimal(data["closing_balance"]) == await _chart_balance(client, own, "5000") == 100
    assert Decimal(data["total_debit"]) - Decimal(data["total_credit"]) == 100
