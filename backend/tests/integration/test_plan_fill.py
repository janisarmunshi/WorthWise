"""Filling a month's projections (person's figure > recurring > 3-month average) and saving a month once."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text

from app.models.budget import Budget
from app.models.plan import PlanLine, PlanMonth, PlanOverride
from app.models.recurring_entry import RecurringEntry
from app.services.plan import Suggestion, average_actuals, ensure_saved, suggest
from tests.integration.helpers import TEST_DB_URL, book, make_org, post_txn

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")


async def _world(env, currency="USD"):
    client, sys_sessions, _ = env
    own, _org = await make_org(client, currency=currency)
    b = await book(client, own)
    async with sys_sessions() as s:
        hh = (await s.execute(text("SELECT household_id FROM project WHERE id = :p"), {"p": b["project"]})).scalar_one()
    return client, own, b, hh, uuid.UUID(b["project"])


def _recurring(hh, project, account, other, amount, start, currency="USD"):
    return RecurringEntry(
        household_id=hh, project_id=project, name="Rent", currency=currency, frequency="monthly",
        interval=1, start_date=start, mode="post", active=True, next_index=0, next_due=start,
        lines=[{"account_id": str(account), "direction": "debit", "amount": amount},
               {"account_id": str(other), "direction": "credit", "amount": amount}],
    )


async def test_average_counts_empty_months_as_zero(env):
    client, own, b, hh, project = await _world(env)
    await post_txn(client, own, b, "300", day="2026-10-10")
    await post_txn(client, own, b, "600", day="2026-12-05")
    await post_txn(client, own, b, "999", day="2027-01-02")  # the plan month itself never counts
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        avg = await average_actuals(s, household_id=hh, project_id=project, period="2027-01",
                                    today=date(2027, 1, 10))
    assert avg[uuid.UUID(b["expense"])] == Decimal("300")  # (300 + 0 + 600) / 3


async def test_average_starts_at_first_activity(env):
    client, own, b, hh, project = await _world(env)
    await post_txn(client, own, b, "400", day="2026-12-05")  # first entry ever: one month to average
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        avg = await average_actuals(s, household_id=hh, project_id=project, period="2027-01",
                                    today=date(2027, 1, 10))
    assert avg[uuid.UUID(b["expense"])] == Decimal("400")


async def test_suggest_order(env):
    client, own, b, hh, project = await _world(env)
    expense, income, cash = (uuid.UUID(b[k]) for k in ("expense", "income", "cash"))
    rent = uuid.UUID(b["codes"]["5100"]) if "5100" in b["codes"] else None
    await post_txn(client, own, b, "300", day="2026-12-05")
    await post_txn(client, own, b, "500", day="2026-12-06", debit=b["cash"], credit=b["income"])
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        s.add(_recurring(hh, project, expense, cash, "2000", date(2026, 11, 3)))
        s.add(PlanOverride(household_id=hh, project_id=project, account_id=income, from_period="2026-12", amount=Decimal("2600")))
        await s.commit()
        got = await suggest(s, household_id=hh, project_id=project, period="2027-01", today=date(2027, 1, 10))
    assert got[expense] == Suggestion(Decimal("2000"), "recurring")
    assert got[income] == Suggestion(Decimal("2600"), "yours")
    assert rent is None or rent not in got


async def test_only_month_override_beats_carry(env):
    _client, _own, b, hh, project = await _world(env)
    expense = uuid.UUID(b["expense"])
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        s.add(PlanOverride(household_id=hh, project_id=project, account_id=expense, from_period="2027-01", amount=Decimal("100")))
        s.add(PlanOverride(household_id=hh, project_id=project, account_id=expense, from_period="2027-02", amount=Decimal("50"), only_month=True))
        await s.commit()
        assert (await suggest(s, household_id=hh, project_id=project, period="2027-02"))[expense].amount == Decimal("50")
        assert (await suggest(s, household_id=hh, project_id=project, period="2027-03"))[expense].amount == Decimal("100")


async def test_ensure_saved_once(env):
    client, own, b, hh, project = await _world(env)
    await post_txn(client, own, b, "300", day="2026-12-05")
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        s.add(Budget(household_id=hh, project_id=project, name="Home", currency="USD", period="2026-12",
                     limit_amount=Decimal("7000"), carry_forward=True))
        s.add(Budget(household_id=hh, project_id=project, name="Old", currency="USD", period="2026-11",
                     limit_amount=Decimal("1"), carry_forward=True))
        await s.commit()
        first = await ensure_saved(s, household_id=hh, project_id=project, today=date(2027, 1, 10))
        await s.commit()
        second = await ensure_saved(s, household_id=hh, project_id=project, today=date(2027, 1, 11))
        assert first is not None and second is not None and first.id == second.id
        assert (await s.execute(select(func.count()).select_from(PlanMonth))).scalar_one() == 1
        [line] = (await s.execute(select(PlanLine))).scalars().all()
        assert line.period == "2027-01" and line.original_amount == line.amount == Decimal("300")
        assert line.source == "average" and line.edited is False
        jan = (await s.execute(select(Budget).where(Budget.period == "2027-01"))).scalars().all()
        assert [(x.name, x.limit_amount, x.carry_forward) for x in jan] == [("Home", Decimal("7000"), True)]


async def test_future_months_average_the_latest_complete_months(env):
    client, own, b, hh, project = await _world(env)
    await post_txn(client, own, b, "300", day="2026-11-05")
    await post_txn(client, own, b, "600", day="2026-12-05")
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        # on 10 Jan 2027, April's 3 months before it (Jan-Mar) have not happened: use Oct-Dec
        avg = await average_actuals(s, household_id=hh, project_id=project, period="2027-04",
                                    today=date(2027, 1, 10))
    assert avg[uuid.UUID(b["expense"])] == Decimal("450")  # (300 + 600) / 2, books start in November


async def test_archived_categories_get_no_new_projections(env):
    client, own, b, hh, project = await _world(env)
    expense, cash = uuid.UUID(b["expense"]), uuid.UUID(b["cash"])
    await post_txn(client, own, b, "300", day="2026-12-05")
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        s.add(_recurring(hh, project, expense, cash, "2000", date(2026, 11, 3)))
        await s.execute(text("UPDATE account SET is_active = false WHERE id = :a"), {"a": expense})
        await s.commit()
        got = await suggest(s, household_id=hh, project_id=project, period="2027-01", today=date(2027, 1, 10))
    assert expense not in got
