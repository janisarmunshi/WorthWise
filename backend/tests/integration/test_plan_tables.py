"""The saved monthly plan tables: one line per category per month, and household isolation."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.db import set_rls_context
from app.models.plan import PlanLine
from tests.integration.helpers import API, TEST_DB_URL, book, make_org

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")


async def _household_id(sys_sessions, project_id: str):
    async with sys_sessions() as s:
        return (await s.execute(text("SELECT household_id FROM project WHERE id = :p"), {"p": project_id})).scalar_one()


def _line(household_id, project_id, account_id, amount="100"):
    return PlanLine(
        household_id=household_id, project_id=project_id, period="2027-01", account_id=account_id,
        original_amount=Decimal(amount), amount=Decimal(amount), source="average",
    )


async def test_plan_line_unique_per_month(env):
    client, sys_sessions, _ = env
    own, _org = await make_org(client)
    b = await book(client, own)
    hh = await _household_id(sys_sessions, b["project"])
    async with sys_sessions() as s:
        s.add(_line(hh, b["project"], b["expense"]))
        await s.commit()
        s.add(_line(hh, b["project"], b["expense"], "200"))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_rls_hides_other_household_plan(env):
    client, sys_sessions, app_sessions = env
    own_a, _ = await make_org(client)
    own_b, _ = await make_org(client)
    a = await book(client, own_a)
    b = await book(client, own_b)
    hh_a = await _household_id(sys_sessions, a["project"])
    hh_b = await _household_id(sys_sessions, b["project"])
    async with sys_sessions() as s:
        s.add(_line(hh_a, a["project"], a["expense"]))
        await s.commit()
    async with app_sessions() as s:
        async with s.begin():
            await set_rls_context(s, household_id=str(hh_b), user_id=None)
            assert (await s.execute(select(PlanLine))).scalars().all() == []
        async with s.begin():
            await set_rls_context(s, household_id=str(hh_a), user_id=None)
            assert len((await s.execute(select(PlanLine))).scalars().all()) == 1
