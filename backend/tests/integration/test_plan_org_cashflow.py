"""Whole-organization plan, the worker's monthly save, and the projected/actual cash flow."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.core import db as core_db
from app.models.loan import Loan, LoanInstallment
from app.models.plan import PlanMonth
from app.services.plan import period_bounds, period_of, shift_period
from tests.integration.helpers import API, TEST_DB_URL, add_rate, auth, book, dev, make_org, post_txn

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

TODAY = date.today()
NOW = period_of(TODAY)
LAST = shift_period(NOW, -1)


def day(period: str, d: int = 5) -> str:
    return f"{period}-{d:02d}"


async def _org_plan(client, headers, period=NOW):
    return await client.get(f"{API}/plans/organization", params={"period": period}, headers=headers)


async def test_org_view_totals_converted(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    home = await book(client, own, "Home")
    ghana = await book(client, own, "Ghana", currency="GHS")
    await add_rate(client, own, "GHS", "USD", "0.1", day(LAST, 1))
    await post_txn(client, own, home, "100", day=day(NOW, 1))
    await post_txn(client, own, ghana, "700", day=day(NOW, 1), currency="GHS")
    r = await _org_plan(client, own)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["currency"] == "USD"
    by_name = {p["name"]: p for p in body["projects"]}
    assert float(by_name["Ghana"]["spending"]["actual"]) == pytest.approx(70)
    assert by_name["Ghana"]["currency"] == "GHS" and by_name["Ghana"]["missing_rates"] == []
    assert float(body["totals"]["spending"]["actual"]) == pytest.approx(170)


async def test_org_view_missing_rate(env):
    client, _, _ = env
    own, _ = await make_org(client, currency="USD")
    home = await book(client, own, "Home")
    ghana = await book(client, own, "Ghana", currency="GHS")
    await post_txn(client, own, home, "100", day=day(NOW, 1))
    await post_txn(client, own, ghana, "700", day=day(NOW, 1), currency="GHS")
    body = (await _org_plan(client, own)).json()
    ghana_row = next(p for p in body["projects"] if p["name"] == "Ghana")
    assert ghana_row["missing_rates"] and ghana_row["missing_rates"][0]["from_currency"] == "GHS"
    assert float(body["totals"]["spending"]["actual"]) == pytest.approx(100)  # Ghana left out


async def test_org_view_needs_org_wide(env):
    client, _, _ = env
    own, org = await make_org(client)
    b = await book(client, own)
    viewer = auth(dev("vi", org, "viewer"))
    assert (await client.get(f"{API}/me", headers=viewer)).status_code == 200
    r = await client.patch(f"{API}/members/vi/access",
                           json={"project_access": [{"project_id": b["project"], "access_level": "viewer"}]}, headers=own)
    assert r.status_code == 200, r.text
    assert (await _org_plan(client, viewer)).status_code == 403
    assert (await client.get(f"{API}/plans/cash-flow", headers=viewer)).status_code == 403
    assert (await client.get(f"{API}/plans/cash-flow", params={"project_id": b["project"]}, headers=viewer)).status_code == 200


async def test_worker_saves_current_month_once(env, monkeypatch):
    from app.services.plan import save_current_months

    client, sys_sessions, app_sessions = env
    monkeypatch.setattr(core_db, "SessionFactory", app_sessions)
    own, _ = await make_org(client)
    await book(client, own, "Home")
    await book(client, own, "Away")
    await save_current_months(date(2027, 3, 2))
    await save_current_months(date(2027, 3, 3))
    async with sys_sessions() as s:
        months = (await s.execute(select(PlanMonth.period, func.count()).group_by(PlanMonth.period))).all()
    assert [(p, n) for p, n in months if p == "2027-03"] == [("2027-03", 2)]


async def test_cash_flow_projected_and_actual(env):
    client, sys_sessions, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    cash, income = b["cash"], b["income"]
    await post_txn(client, own, b, "1000", day=day(LAST, 5), debit=cash, credit=income)
    await post_txn(client, own, b, "200", day=day(LAST, 9))
    await post_txn(client, own, b, "1500", day=day(NOW, 1), debit=cash, credit=income)
    await post_txn(client, own, b, "400", day=day(NOW, 1))
    in_two = shift_period(NOW, 2)
    async with sys_sessions() as s:
        hh = (await s.execute(text("SELECT household_id FROM project WHERE id = :p"), {"p": b["project"]})).scalar_one()
        loan = Loan(household_id=hh, project_id=uuid.UUID(b["project"]), name="Car", currency="USD",
                    principal=Decimal("1000"), annual_rate=Decimal("10"), tenure_months=10,
                    first_due=period_bounds(in_two)[0], emi=Decimal("110"),
                    loan_account_id=uuid.UUID(b["card"]), interest_account_id=uuid.UUID(b["expense"]),
                    pay_account_id=uuid.UUID(cash))
        s.add(loan)
        await s.flush()
        s.add(LoanInstallment(household_id=hh, loan_id=loan.id, number=1, due_date=period_bounds(in_two)[0],
                              principal=Decimal("100"), interest=Decimal("10"), balance_after=Decimal("900")))
        await s.commit()
    r = await client.get(f"{API}/plans/cash-flow", params={"project_id": b["project"], "months_back": 1,
                                                          "months_ahead": 3}, headers=own)
    assert r.status_code == 200, r.text
    months = {m["month"]: m for m in r.json()["months"]}
    assert [m["kind"] for m in r.json()["months"]] == ["past", "current", "future", "future", "future"]
    last, now, nxt, two = months[LAST], months[NOW], months[shift_period(NOW, 1)], months[in_two]
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    assert (f(last["starts_with"]), f(last["actual_in"]), f(last["actual_out"]), f(last["ends_with_actual"])) == (0, 1000, 200, 800)
    assert (f(now["starts_with"]), f(now["actual_in"]), f(now["actual_out"]), f(now["ends_with_actual"])) == (800, 1500, 400, 1900)
    # current month planned from last month's average: 1000 in, 200 out; already exceeded, so it ends at today's 1900
    assert (f(now["projected_in"]), f(now["projected_out"]), f(now["ends_with_projected"])) == (1000, 200, 1900)
    assert (f(nxt["starts_with"]), f(nxt["projected_in"]), f(nxt["projected_out"]), f(nxt["ends_with_projected"])) == (1900, 1000, 200, 2700)
    assert (f(two["loan_principal"]), f(two["ends_with_projected"])) == (100, 3400)


async def test_moving_money_between_cash_accounts_is_not_money_in_or_out(env):
    client, _, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    bank, wallet, income = b["cash"], b["codes"]["1110"], b["income"]
    await post_txn(client, own, b, "1000", day=day(LAST, 5), debit=bank, credit=income)
    await post_txn(client, own, b, "300", day=day(LAST, 6), debit=wallet, credit=bank)
    await post_txn(client, own, b, "200", day=day(LAST, 9))
    await post_txn(client, own, b, "500", day=day(NOW, 1), debit=wallet, credit=bank)
    r = await client.get(f"{API}/plans/cash-flow", params={"project_id": b["project"], "months_back": 1, "months_ahead": 3}, headers=own)
    assert r.status_code == 200, r.text
    months = {m["month"]: m for m in r.json()["months"]}
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    last, now = months[LAST], months[NOW]
    assert (f(last["actual_in"]), f(last["actual_out"]), f(last["ends_with_actual"])) == (1000, 200, 800)
    assert (f(now["actual_in"]), f(now["actual_out"]), f(now["ends_with_actual"])) == (0, 0, 800)
    # nothing planned has happened yet this month: 800 + 1000 in - 200 out
    assert f(now["ends_with_projected"]) == 1600
