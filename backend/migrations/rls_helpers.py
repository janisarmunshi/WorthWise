"""Helpers to install/remove RLS inside Alembic migrations."""

from __future__ import annotations

from alembic import op

from app.db.rls import GUC_FUNCTIONS, SPECIAL_POLICIES, household_scoped_policy_sql

# Tables that exist by the end of the 0001 baseline migration. Later migrations that add new
# household-scoped tables (e.g. 0002_add_budget_table) install their own RLS policy inline,
# scoped to just that table, rather than through these baseline-only helpers.
BASELINE_HOUSEHOLD_SCOPED_TABLES = [
    "project",
    "role",
    "account",
    "exchange_rate",
    "transaction",
    "payee",
    "rule",
]


def install_rls() -> None:
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for table in BASELINE_HOUSEHOLD_SCOPED_TABLES:
        for stmt in household_scoped_policy_sql(table):
            op.execute(stmt)
    for stmt in SPECIAL_POLICIES:
        op.execute(stmt)


def uninstall_rls() -> None:
    extra = [
        "household",
        "household_member",
        "member_project_access",
        "account_project_visibility",
    ]
    for table in [*BASELINE_HOUSEHOLD_SCOPED_TABLES, *extra]:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")
    op.execute("DROP FUNCTION IF EXISTS app_current_household();")
    op.execute("DROP FUNCTION IF EXISTS app_current_user();")

