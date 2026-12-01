"""End-to-end integration test against a real Postgres (RLS, seeded COA, split, redaction).

Opt-in: only runs when ``WW_TEST_DATABASE_URL`` points at a disposable Postgres, e.g.

    WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@localhost:5442/worthwise \
    WW_MASTER_KEY=$(python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())") \
    uv run pytest tests/integration -q

It is skipped in the default (DB-free) test run.
"""

from __future__ import annotations

import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload

import app.models  # noqa: F401  (register all tables)
from app.core.db import set_rls_context
from app.db.base import Base
from app.db.rls import all_rls_statements
from app.models.account import Account
from app.models.enums import EntryDirection, SplitMode
from app.models.transaction import Transaction, TransactionLine
from app.models.user import AppUser
from app.schemas.transaction import TransactionRead
from app.services.ledger import compute_split
from app.services.provisioning import create_household

TEST_DB_URL = os.getenv("WW_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL,
    reason="set WW_TEST_DATABASE_URL to run integration tests",
)


@pytest.fixture
async def engine():
    eng = create_async_engine(TEST_DB_URL, future=True)
    async with eng.begin() as conn:
        # Full reset: dropping the schema also removes RLS policies (which cross-depend on tables
        # and would otherwise block a plain drop_all).
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
        for stmt in all_rls_statements():
            await conn.execute(text(stmt))
        # RLS is bypassed for superusers/BYPASSRLS roles. Real deployments MUST connect as a
        # non-superuser app role; we create one here so the isolation test is meaningful.
        await conn.execute(
            text(
                "DO $$ BEGIN "
                "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ww_app') THEN "
                "CREATE ROLE ww_app NOSUPERUSER NOBYPASSRLS; END IF; END $$;"
            )
        )
        await conn.execute(text("GRANT USAGE ON SCHEMA public TO ww_app"))
        await conn.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE, DELETE "
                "ON ALL TABLES IN SCHEMA public TO ww_app"
            )
        )
        # The connecting role must be a member of ww_app for `SET LOCAL ROLE ww_app` (used by
        # test_rls_blocks_cross_household) to succeed — grant it to whichever role this test
        # session is actually running as.
        await conn.execute(text("GRANT ww_app TO CURRENT_USER"))
    yield eng
    await eng.dispose()


async def test_full_flow_split_and_redaction(engine):
    Session = async_sessionmaker(engine, expire_on_commit=False)

    # --- provision an owner + household (seeds COA, owner membership, DEK) ---
    async with Session() as s, s.begin():
        owner = AppUser(auth_subject=f"auth|{uuid.uuid4()}", email="owner@example.com")
        s.add(owner)
        await s.flush()
        await set_rls_context(s, household_id=None, user_id=str(owner.id))
        household = await create_household(
            s, owner=owner, name="Munshi Family", base_currency="INR", auth_org_id=uuid.uuid4()
        )
        household_id = household.id
        owner_id = owner.id

    # COA seeded?
    async with Session() as s, s.begin():
        await set_rls_context(s, household_id=str(household_id), user_id=str(owner_id))
        accounts = (await s.execute(Account.__table__.select())).fetchall()
        assert len(accounts) >= 25, "COA template should have seeded"
        by_code = {a.code: a.id for a in accounts}
        salary = by_code["4100"]  # income
        bank = by_code["1120"]  # asset

    # --- post a transaction with a 70% primary / 30% shadow split ---
    async with Session() as s, s.begin():
        await set_rls_context(s, household_id=str(household_id), user_id=str(owner_id))
        # create a project first
        from app.models.project import Project

        project = Project(household_id=household_id, name="Personal", base_currency="INR")
        s.add(project)
        await s.flush()

        amount = Decimal("100000")  # salary of 1,00,000; 70k on-book, 30k shadow
        split = compute_split(amount, mode=SplitMode.percent, percent=Decimal("70"))
        txn = Transaction(
            household_id=household_id,
            project_id=project.id,
            date=date(2026, 6, 30),
            currency="INR",
            description="June salary",
            entered_by=owner_id,
        )
        txn.lines.append(
            TransactionLine(
                account_id=bank,
                direction=EntryDirection.debit,
                amount=amount,
                split_mode=SplitMode.percent,
                primary_amount=split.primary_amount,
                shadow_amount=split.shadow_amount,
            )
        )
        txn.lines.append(
            TransactionLine(
                account_id=salary,
                direction=EntryDirection.credit,
                amount=amount,
                split_mode=SplitMode.percent,
                primary_amount=split.primary_amount,
                shadow_amount=split.shadow_amount,
            )
        )
        s.add(txn)
        await s.flush()
        txn_id = txn.id

    # --- read back and verify redaction both ways ---
    async with Session() as s, s.begin():
        await set_rls_context(s, household_id=str(household_id), user_id=str(owner_id))
        loaded = (
            await s.execute(
                Transaction.__table__.select().where(Transaction.id == txn_id)
            )
        ).fetchone()
        assert loaded is not None

        txn_orm = (
            await s.execute(
                select(Transaction)
                .where(Transaction.id == txn_id)
                .options(selectinload(Transaction.lines))
            )
        ).scalar_one()

        # authorized view: shadow visible, amount is full 100k
        full = TransactionRead.from_transaction(txn_orm, can_view_shadow=True)
        assert full.lines[0].amount == Decimal("100000.0000")
        assert full.lines[0].shadow_amount == Decimal("30000.0000")
        assert full.lines[0].restricted is False

        # redacted view: only the 70k primary shows, shadow hidden
        redacted = TransactionRead.from_transaction(txn_orm, can_view_shadow=False)
        assert redacted.lines[0].amount == Decimal("70000.0000")
        assert redacted.lines[0].shadow_amount is None
        assert redacted.lines[0].restricted is True


async def test_create_household_flushes_seeded_rows_before_returning(engine):
    """create_household's seeded Account/HouseholdMember rows must be flushed under that
    household's own RLS context before it returns — otherwise a caller that changes the RLS
    context afterward (e.g. to provision a second household) can trigger an autoflush that inserts
    the first household's still-pending rows under the wrong context, violating RLS.
    """
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        ua = AppUser(auth_subject=f"auth|{uuid.uuid4()}")
        ub = AppUser(auth_subject=f"auth|{uuid.uuid4()}")
        s.add_all([ua, ub])
        await s.flush()
        await set_rls_context(s, household_id=None, user_id=str(ua.id))
        await create_household(
            s, owner=ua, name="A", base_currency="INR", auth_org_id=uuid.uuid4()
        )
        # Switching context before provisioning the next household must not blow up any rows
        # left pending by the first call.
        await set_rls_context(s, household_id=None, user_id=str(ub.id))
        await create_household(
            s, owner=ub, name="B", base_currency="USD", auth_org_id=uuid.uuid4()
        )


async def test_rls_blocks_cross_household(engine):
    """A session scoped to household A must not see household B's accounts."""
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as s, s.begin():
        ua = AppUser(auth_subject=f"auth|{uuid.uuid4()}")
        ub = AppUser(auth_subject=f"auth|{uuid.uuid4()}")
        s.add_all([ua, ub])
        await s.flush()
        await set_rls_context(s, household_id=None, user_id=str(ua.id))
        ha = await create_household(
            s, owner=ua, name="A", base_currency="INR", auth_org_id=uuid.uuid4()
        )
        await set_rls_context(s, household_id=None, user_id=str(ub.id))
        hb = await create_household(
            s, owner=ub, name="B", base_currency="USD", auth_org_id=uuid.uuid4()
        )
        ha_id, hb_id, ua_id = ha.id, hb.id, ua.id

    async with Session() as s, s.begin():
        # scoped to A as user A: should see A's accounts, none of B's.
        # Switch to the non-superuser app role so RLS is actually enforced.
        await set_rls_context(s, household_id=str(ha_id), user_id=str(ua_id))
        await s.execute(text("SET LOCAL ROLE ww_app"))
        rows = (await s.execute(Account.__table__.select())).fetchall()
        hh_ids = {r.household_id for r in rows}
        assert hh_ids == {ha_id}
        assert hb_id not in hh_ids
