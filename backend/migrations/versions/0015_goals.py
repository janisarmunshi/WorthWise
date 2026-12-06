"""savings goals

* ``goal`` (household RLS policy, ``ww_app`` grants when that role exists). Nothing is updated.

Revision ID: 0015_goals
Revises: 0014_holdings
Create Date: 2026-12-06
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0015_goals"
down_revision = "0014_holdings"
branch_labels = None
depends_on = None

TABLE = "goal"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(TABLE):
        op.create_table(
            TABLE,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False), sa.Column("target_amount", sa.Numeric(20, 4), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False), sa.Column("target_date", sa.Date(), nullable=True),
            _uuid("account_id", nullable=True), sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_goal_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_goal_account_id_account"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_goal")),
        )
        op.create_index(op.f("ix_goal_household_id"), TABLE, ["household_id"], unique=False)
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    if not {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": TABLE})}:
        for stmt in household_scoped_policy_sql(TABLE):
            op.execute(stmt)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {TABLE} TO ww_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
