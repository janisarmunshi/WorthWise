"""add budget table

Revision ID: 0002_add_budget_table
Revises: 0001_foundation_baseline
Create Date: 2026-09-19
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_add_budget_table"
down_revision = "0001_foundation_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=50), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("limit_amount", sa.Numeric(20, 4), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_budget_household_id_household"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_budget_project_id_project"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_budget")),
    )
    op.create_index(op.f("ix_budget_household_id"), "budget", ["household_id"], unique=False)
    op.create_index(op.f("ix_budget_project_id"), "budget", ["project_id"], unique=False)

    # household-scoped RLS, matching the pattern in app.db.rls.household_scoped_policy_sql
    op.execute("ALTER TABLE budget ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE budget FORCE ROW LEVEL SECURITY;")
    op.execute("DROP POLICY IF EXISTS budget_isolation ON budget;")
    op.execute(
        "CREATE POLICY budget_isolation ON budget "
        "USING (household_id = app_current_household()) "
        "WITH CHECK (household_id = app_current_household());"
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS budget_isolation ON budget;")
    op.execute("ALTER TABLE budget DISABLE ROW LEVEL SECURITY;")
    op.drop_index(op.f("ix_budget_project_id"), table_name="budget")
    op.drop_index(op.f("ix_budget_household_id"), table_name="budget")
    op.drop_table("budget")
