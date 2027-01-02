"""Run the system connection with production's permissions, not the test superuser's.

On the server the background jobs read through ``ww_system``: it bypasses row-level security but may
read only the tables granted to it one by one (and write only ``statement_layout``). The test system
connection is a superuser, so a job that reads a table ``ww_system`` cannot see passes every test and
fails on the server (the debt reminder scan did exactly that, from 29 Dec 2026 to 2 Jan 2027).

``PRODUCTION_SYSTEM_GRANTS`` is a copy of what the migrations grant (checked against them by
``test_migrations.test_production_system_grants_match_the_migrations``, and against the live server on
2 Jan 2027). A migration that grants ``ww_system`` a new table adds it here.
"""

from __future__ import annotations

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from tests.integration.helpers import TEST_DB_URL

ROLE = "ww_system_prod_copy"

PRODUCTION_SYSTEM_GRANTS: dict[str, frozenset[str]] = {
    t: frozenset({"SELECT"})
    for t in (
        "announcement", "announcement_read", "app_user", "debt_reminder_settings", "debtor",
        "deposit_event", "holding", "household", "household_member", "lending", "lending_entry",
        "lending_reminder", "loan", "loan_installment", "member_project_access", "nominee",
        "nominee_project", "notification", "plan_line", "plan_month", "plan_override", "project",
        "recurring_entry", "reminder_pref", "todo", "todo_folder", "todo_pref", "transaction",
        "zakat_audit", "zakat_card", "zakat_settings",
    )
} | {"statement_layout": frozenset({"SELECT", "INSERT", "UPDATE"})}

# granted by hand when the role was created on the server (2026-10-17 rollout plan), not by a migration
GRANTED_AT_SERVER_SETUP = frozenset({"household", "household_member"})


async def production_system_sessions(sys_sessions) -> tuple[async_sessionmaker, AsyncEngine]:
    """A session factory whose connections act as a BYPASSRLS role holding exactly the production grants.

    Roles live in the whole cluster, so the role's old grants in this database are revoked first.
    The caller disposes of the returned engine.
    """
    async with sys_sessions() as s, s.begin():
        await s.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') "
            f"THEN CREATE ROLE {ROLE} NOLOGIN BYPASSRLS; END IF; "
            "EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$"))
        await s.execute(text(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}"))
        await s.execute(text(f"GRANT USAGE ON SCHEMA public TO {ROLE}"))
        for table, privileges in PRODUCTION_SYSTEM_GRANTS.items():
            await s.execute(text(f'GRANT {", ".join(sorted(privileges))} ON "{table}" TO {ROLE}'))
        await s.execute(text(f"GRANT {ROLE} TO CURRENT_USER"))
    eng = create_async_engine(TEST_DB_URL, future=True)

    @event.listens_for(eng.sync_engine, "connect")
    def _narrow(dbapi_conn, _record):
        dbapi_conn.run_async(lambda c: c.execute(f"SET ROLE {ROLE}"))

    return async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession), eng
