"""drop the envelope budget: the monthly plan and the one Budget screen replace it

* refuses to run while ``category_budget`` still holds allocations (export them first)
* drops ``category_budget`` and the ``carryover_mode`` enum type
* ``downgrade`` recreates the empty table as 0003 built it, with its household policy and grants

Revision ID: 0035_drop_envelope
Revises: 0034_monthly_plan
Create Date: 2026-12-26
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0035_drop_envelope"
down_revision = "0034_monthly_plan"
branch_labels = None
depends_on = None

TABLE = "category_budget"


def guard(bind) -> None:
    """Stop the drop when any organization still has envelope allocations."""
    if bind.execute(sa.text("SELECT to_regclass(:t)"), {"t": TABLE}).scalar() is None:
        return
    # Migrations run as the table's owner under FORCE row-level security with no household set, so the
    # policy would hide every row. Lift FORCE for the owner (the table is dropped next anyway) and turn
    # row security off for the count, so a row that is still hidden raises instead of reading as "empty".
    bind.execute(sa.text(f"ALTER TABLE {TABLE} NO FORCE ROW LEVEL SECURITY"))
    bind.execute(sa.text("SET LOCAL row_security = off"))
    if bind.execute(sa.text(f"SELECT EXISTS (SELECT 1 FROM {TABLE})")).scalar():
        raise RuntimeError("category_budget has rows; export them before dropping")


def upgrade() -> None:
    bind = op.get_bind()
    guard(bind)
    op.execute(f"DROP TABLE IF EXISTS {TABLE}")
    op.execute("DROP TYPE IF EXISTS carryover_mode")


def downgrade() -> None:
    carryover_mode = postgresql.ENUM("rollover", "reset", name="carryover_mode")
    carryover_mode.create(op.get_bind(), checkfirst=True)
    op.create_table(
        TABLE,
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("allocated", sa.Numeric(20, 4), nullable=False),
        sa.Column("carryover_mode", postgresql.ENUM(name="carryover_mode", create_type=False), nullable=False),
        sa.Column("hold_for_next_month", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["household.id"], name="fk_category_budget_household_id_household", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], name="fk_category_budget_account_id_account", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_category_budget"),
        sa.UniqueConstraint("household_id", "account_id", "period", name="uq_category_budget_household_id"),
    )
    op.create_index("ix_category_budget_household_id", TABLE, ["household_id"])
    op.create_index("ix_category_budget_account_id", TABLE, ["account_id"])
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for stmt in household_scoped_policy_sql(TABLE):
        op.execute(stmt)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {TABLE} TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON {TABLE} TO ww_system;
            END IF;
        END
        $$;
        """
    )
