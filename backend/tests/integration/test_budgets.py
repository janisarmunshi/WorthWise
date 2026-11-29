"""Integration tests for budget spend computation (app.services.budgets).

Opt-in: only runs when ``WW_TEST_DATABASE_URL`` points at a disposable Postgres — see
``tests/integration/test_end_to_end.py`` for the env vars needed to run this locally.
"""

from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.models  # noqa: F401  (register all tables)
from app.core.db import set_rls_context
from app.db.base import Base
from app.db.rls import all_rls_statements
from app.models.account import Account
from app.models.enums import EntryDirection, SplitMode, TransactionStatus
from app.models.project import Project
from app.models.transaction import Transaction, TransactionLine
from app.models.user import AppUser
from app.services.provisioning import create_household
from app.services.budgets import compute_budget_spend
from app.models.budget import Budget
from app.schemas.budget import BudgetRead

TEST_DB_URL = os.getenv("WW_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL,
    reason="set WW_TEST_DATABASE_URL to run integration tests",
)


@pytest.fixture
async def engine():
    eng = create_async_engine(TEST_DB_URL, future=True)
    async with eng.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
        for stmt in all_rls_statements():
            await conn.execute(text(stmt))
        await conn.execute(
            text(
                "DO $$ BEGIN "
                "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ww_app') THEN "
                "CREATE ROLE ww_app NOSUPERUSER NOBYPASSRLS; END IF; END $$;"
            )
        )
        await conn.execute(text("GRANT USAGE ON SCHEMA public TO ww_app"))
        await conn.execute(
            text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ww_app")
        )
        # See test_end_to_end.py's engine fixture for why this grant is needed.
        await conn.execute(text("GRANT ww_app TO CURRENT_USER"))
    yield eng
    await eng.dispose()


async def _make_household_with_project(session, *, name: str) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    owner = AppUser(auth_subject=f"auth|{uuid.uuid4()}")
    session.add(owner)
    await session.flush()
    await set_rls_context(session, household_id=None, user_id=str(owner.id))
    household = await create_household(
        session, owner=owner, name=name, base_currency="INR", auth_org_id=uuid.uuid4()
    )
    await set_rls_context(session, household_id=str(household.id), user_id=str(owner.id))
    project = Project(household_id=household.id, name=f"{name} Project", base_currency="INR")
    session.add(project)
    await session.flush()
    return household.id, project.id, owner.id


async def _post_expense(session, *, household_id, project_id, bank_id, expense_id, amount: Decimal, on: date) -> None:
    txn = Transaction(
        household_id=household_id,
        project_id=project_id,
        date=on,
        currency="INR",
        description="test expense",
        status=TransactionStatus.posted,
    )
    txn.lines.append(
        TransactionLine(
            account_id=expense_id,
            direction=EntryDirection.debit,
            amount=amount,
            split_mode=SplitMode.none,
            primary_amount=amount,
            shadow_amount=Decimal("0"),
        )
    )
    txn.lines.append(
        TransactionLine(
            account_id=bank_id,
            direction=EntryDirection.credit,
            amount=amount,
            split_mode=SplitMode.none,
            primary_amount=amount,
            shadow_amount=Decimal("0"),
        )
    )
    session.add(txn)
    await session.flush()


async def test_compute_budget_spend_sums_posted_expense_activity_in_project_and_period(engine):
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        household_id, project_id, owner_id = await _make_household_with_project(s, name="Ops")
        accounts = (await s.execute(Account.__table__.select())).fetchall()
        by_code = {a.code: a.id for a in accounts}

        await _post_expense(
            s,
            household_id=household_id,
            project_id=project_id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("15001"),
            on=date(2026, 9, 10),
        )

        spend = await compute_budget_spend(
            s, household_id=household_id, project_id=project_id, period="2026-09"
        )
        assert spend == Decimal("15001")


async def test_compute_budget_spend_excludes_other_periods_and_projects(engine):
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        household_id, project_id, owner_id = await _make_household_with_project(s, name="Ops")
        other_project = Project(household_id=household_id, name="Other Project", base_currency="INR")
        s.add(other_project)
        await s.flush()

        accounts = (await s.execute(Account.__table__.select())).fetchall()
        by_code = {a.code: a.id for a in accounts}

        # Wrong month.
        await _post_expense(
            s,
            household_id=household_id,
            project_id=project_id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("500"),
            on=date(2026, 8, 15),
        )
        # Wrong project.
        await _post_expense(
            s,
            household_id=household_id,
            project_id=other_project.id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("700"),
            on=date(2026, 9, 5),
        )
        # Right project + period.
        await _post_expense(
            s,
            household_id=household_id,
            project_id=project_id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("300"),
            on=date(2026, 9, 20),
        )

        spend = await compute_budget_spend(
            s, household_id=household_id, project_id=project_id, period="2026-09"
        )
        assert spend == Decimal("300")


async def test_compute_budget_spend_household_wide_when_project_id_is_none(engine):
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        household_id, project_id, owner_id = await _make_household_with_project(s, name="Ops")
        other_project = Project(household_id=household_id, name="Other Project", base_currency="INR")
        s.add(other_project)
        await s.flush()

        accounts = (await s.execute(Account.__table__.select())).fetchall()
        by_code = {a.code: a.id for a in accounts}

        await _post_expense(
            s,
            household_id=household_id,
            project_id=project_id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("100"),
            on=date(2026, 9, 5),
        )
        await _post_expense(
            s,
            household_id=household_id,
            project_id=other_project.id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("200"),
            on=date(2026, 9, 6),
        )

        spend = await compute_budget_spend(
            s, household_id=household_id, project_id=None, period="2026-09"
        )
        assert spend == Decimal("300")


async def test_budget_read_flags_over_budget_once_spend_exceeds_limit(engine):
    """Reproduces the reported scenario: a 15000 budget with a 15001 posted expense against it
    must come back from BudgetRead with spent=15001 and is_over_budget=True.
    """
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        household_id, project_id, owner_id = await _make_household_with_project(s, name="Ops")
        accounts = (await s.execute(Account.__table__.select())).fetchall()
        by_code = {a.code: a.id for a in accounts}

        budget = Budget(
            household_id=household_id,
            project_id=project_id,
            name="Monthly Ops",
            kind="project",
            currency="INR",
            period="2026-09",
            limit_amount=Decimal("15000"),
        )
        s.add(budget)
        await s.flush()

        await _post_expense(
            s,
            household_id=household_id,
            project_id=project_id,
            bank_id=by_code["1120"],
            expense_id=by_code["5300"],
            amount=Decimal("15001"),
            on=date(2026, 9, 10),
        )

        spend = await compute_budget_spend(
            s, household_id=household_id, project_id=budget.project_id, period=budget.period
        )
        read = BudgetRead.from_budget(budget, spent=spend)
        assert read.spent == Decimal("15001")
        assert read.is_over_budget is True


async def test_budget_read_not_over_budget_while_expense_is_still_pending(engine):
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        household_id, project_id, owner_id = await _make_household_with_project(s, name="Ops")
        accounts = (await s.execute(Account.__table__.select())).fetchall()
        by_code = {a.code: a.id for a in accounts}

        budget = Budget(
            household_id=household_id,
            project_id=project_id,
            name="Monthly Ops",
            kind="project",
            currency="INR",
            period="2026-09",
            limit_amount=Decimal("15000"),
        )
        s.add(budget)
        await s.flush()

        # Draft (pending) expense — status defaults to draft, never posted.
        txn = Transaction(
            household_id=household_id,
            project_id=project_id,
            date=date(2026, 9, 10),
            currency="INR",
            description="pending expense",
        )
        txn.lines.append(
            TransactionLine(
                account_id=by_code["5300"],
                direction=EntryDirection.debit,
                amount=Decimal("15001"),
                split_mode=SplitMode.none,
                primary_amount=Decimal("15001"),
                shadow_amount=Decimal("0"),
            )
        )
        txn.lines.append(
            TransactionLine(
                account_id=by_code["1120"],
                direction=EntryDirection.credit,
                amount=Decimal("15001"),
                split_mode=SplitMode.none,
                primary_amount=Decimal("15001"),
                shadow_amount=Decimal("0"),
            )
        )
        s.add(txn)
        await s.flush()

        spend = await compute_budget_spend(
            s, household_id=household_id, project_id=budget.project_id, period=budget.period
        )
        assert spend == Decimal("0")
