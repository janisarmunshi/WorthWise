"""Every figure column splits into Primary | Secondary | Total (design section 3).

One organisation (INR), one project:

* X, 03-01: bank debit 100 (70 + 30) / income credit 100 (70 + 30).
* Y, 03-02: expense debit 60 (0 + 60) / bank credit 60 (0 + 60).

Callers: the owner (sees secondary parts) and a restricted admin (no secondary access anywhere).
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency, signed
from tests.integration.test_hidden_at_rest_figures import _line, _post, _world
from tests.integration.test_statements import report, value

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

D = Decimal
SPLIT = ("trial-balance", "profit-loss", "balance-sheet", "cash-flow-statement", "net-worth")


async def _books(client):
    org = uuid.uuid4()
    own = auth(dev("own", org, "owner"))
    await set_org_currency(client, own)
    project = (await client.post(f"{API}/projects", json={"name": "P"}, headers=own)).json()["id"]
    codes = {x["code"]: x["id"] for x in (await client.get(f"{API}/accounts", headers=own)).json()}
    bank, income, expense = codes["1120"], codes["4100"], codes["5300"]
    await _post(client, own, project, "2026-03-01", [
        _line(bank, "debit", "100", "70"), _line(income, "credit", "100", "70")])
    await _post(client, own, project, "2026-03-02", [
        _line(expense, "debit", "60", "0"), _line(bank, "credit", "60", "0")])
    rm = auth(signed("rm", org_id=org, org_role="admin",
                     permissions=["transaction.create", "report.view"]))
    assert (await client.get(f"{API}/me", headers=rm)).status_code == 200
    return {"own": own, "rm": rm, "bank": bank, "income": income, "expense": expense}


def _groups(rep) -> dict[str, dict[str, str]]:
    """group -> part -> column key"""
    out: dict[str, dict[str, str]] = {}
    for c in rep["columns"]:
        if c.get("part") is not None:
            out.setdefault(c["group"], {})[c["part"]] = c["key"]
    return out


async def test_owner_sees_each_part(env):
    client, _, _ = env
    w = await _books(client)
    pl = await report(client, w["own"], "profit-loss", date_from="2026-01-01")
    assert [value(pl, "total:income", k) for k in ("total~primary", "total~secondary", "total")] \
        == [D(70), D(30), D(100)]
    assert (value(pl, "total:expense", "total~primary"),
            value(pl, "total:expense", "total~secondary"),
            value(pl, "total:expense", "total")) == (D(0), D(60), D(60))
    assert [(c["key"], c["kind"], c["part"], c["group"]) for c in pl["columns"]] == [
        ("total~primary", "part", "primary", "total"),
        ("total~secondary", "part", "secondary", "total"),
        ("total", "total", "total", "total"),
    ]
    # every split report adds up across: Total = Primary + Secondary in every cell
    for name in SPLIT:
        rep = await report(client, w["own"], name, date_from="2026-01-01")
        assert _groups(rep), name
        for row in rep["rows"]:
            if row["percent"]:
                continue
            for parts in _groups(rep).values():
                p, s, t = (value(rep, row["key"], parts[k])
                           for k in ("primary", "secondary", "total"))
                if t is not None:
                    assert p + s == t, (name, row["key"], parts)


async def test_trial_balance_puts_each_part_on_its_own_side(env):
    client, _, _ = env
    w = await _books(client)
    tb = await report(client, w["own"], "trial-balance")
    # bank: primary net debit 70, secondary net credit 30
    assert [value(tb, f"account:{w['bank']}", k) for k in
            ("total:debit~primary", "total:debit~secondary", "total:debit",
             "total:credit~primary", "total:credit~secondary", "total:credit")] == \
           [D(70), D(0), D(70), D(0), D(30), D(30)]
    assert tb["balanced"] is True


async def test_without_access_secondary_is_zero_and_total_is_primary(env):
    client, _, _ = env
    w = await _books(client)
    for name in SPLIT:
        rep = await report(client, w["rm"], name, date_from="2026-01-01")
        assert rep["restricted"] is True, name
        groups = _groups(rep)
        assert groups, name
        for parts in groups.values():
            for row in rep["rows"]:
                s = value(rep, row["key"], parts["secondary"])
                assert s in (None, D(0)), (name, row["key"], parts)
                if not row["percent"]:
                    assert value(rep, row["key"], parts["total"]) == \
                        value(rep, row["key"], parts["primary"]), (name, row["key"], parts)
    pl = await report(client, w["rm"], "profit-loss", date_from="2026-01-01")
    assert [value(pl, "total:income", k) for k in ("total~primary", "total~secondary", "total")] \
        == [D(70), D(0), D(70)]
    tb = await report(client, w["rm"], "trial-balance")
    assert [value(tb, f"account:{w['bank']}", k) for k in
            ("total:debit~primary", "total:debit~secondary", "total:debit")] == [D(70), D(0), D(70)]
    assert tb["balanced"] is True
    bs = await report(client, w["rm"], "balance-sheet")
    assert bs["balanced"] is True


async def test_periods_side_by_side_split_each_period(env):
    client, _, _ = env
    w = await _books(client)
    pl = await report(client, w["own"], "profit-loss", date_from="2026-01-01", columns="month")
    assert value(pl, "total:income", "month:2026-03-01~primary") == D(70)
    assert value(pl, "total:income", "month:2026-03-01~secondary") == D(30)
    assert value(pl, "total:income", "month:2026-03-01") == D(100)


async def test_comparison_change_is_on_total(env):
    client, _, _ = env
    w = await _books(client)
    pl = await report(client, w["own"], "profit-loss", date_from="2026-03-01",
                      date_to="2026-03-31", compare="previous")
    keys = [c["key"] for c in pl["columns"]]
    assert keys[-2:] == ["change", "change_pct"]
    assert [c["part"] for c in pl["columns"]][-2:] == [None, None]
    assert value(pl, "total:income", "change") == D(100)
    assert value(pl, "total:income", "change_pct") is None  # nothing the period before


async def test_entered_view_columns_split_per_currency(env):
    client, _, _ = env
    w = await _books(client)
    tb = await report(client, w["own"], "trial-balance", currency_view="entered")
    assert [c["key"] for c in tb["columns"]][:3] == [
        "INR:debit~primary", "INR:debit~secondary", "INR:debit"]


async def test_analysis_and_net_worth_chart_stay_unsplit(env):
    client, _, _ = env
    w = await _books(client)
    an = await report(client, w["own"], "analysis", date_from="2026-01-01")
    assert all(c.get("part") is None for c in an["columns"])
    nw = await report(client, w["own"], "net-worth", date_from="2026-01-01")
    assert [s["key"] for s in nw["series"]] == ["total"]
    assert D(nw["series"][0]["points"][-1]["net_worth"]) == D(40)


async def test_mixed_member_sees_secondary_only_where_allowed(env):
    client, sysdb, _ = env
    w = await _world(client, sysdb)
    pl = await report(client, w["mx"], "profit-loss", columns="project")
    income = "total:income"
    # A: E1 + E2, each with a 30 secondary part; B: E3, whose secondary part the member can't see
    assert value(pl, income, f"{w['a']}~secondary") == D(60)
    assert value(pl, income, f"{w['a']}~primary") == D(90)
    assert value(pl, income, f"{w['b']}~secondary") == D(0)
    assert value(pl, income, f"{w['b']}~primary") == D(150)
    assert value(pl, income, f"{w['b']}") == D(150)


async def test_entries_list_shows_each_part(env):
    from tests.integration.test_drilldown import entries

    client, _, _ = env
    w = await _books(client)
    for who, want in (("own", (D(70), D(30), D(100))), ("rm", (D(70), D(0), D(70)))):
        pl = await report(client, w[who], "profit-loss", date_from="2026-01-01")
        found = await entries(client, w[who], pl, "total:income", "total")
        assert len(found["entries"]) == 1, who
        row = found["entries"][0]
        assert tuple(D(row[k]) for k in ("primary", "secondary", "amount")) == want, who
        assert tuple(D(row[k]) for k in
                     ("converted_primary", "converted_secondary", "converted")) == want, who
        sub = found["subtotals"][0]
        assert tuple(D(sub[k]) for k in ("primary", "secondary", "amount")) == want, who
        assert tuple(D(found[k]) for k in ("total_primary", "total_secondary", "total")) == want
        assert found["restricted"] is (who == "rm")
