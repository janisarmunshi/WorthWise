"""investments and assets: holdings, their trades and prices

* ``holding``, ``holding_trade`` and ``holding_price`` (household RLS policies, ``ww_app`` grants
  when that role exists). Nothing is updated.

Revision ID: 0014_holdings
Revises: 0013_loans
Create Date: 2026-12-06
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0014_holdings"
down_revision = "0013_loans"
branch_labels = None
depends_on = None

TABLES = ("holding", "holding_trade", "holding_price")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("holding"):
        op.create_table(
            "holding",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("project_id", nullable=False), _uuid("account_id", nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False), sa.Column("kind", sa.String(length=30), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False), sa.Column("symbol", sa.String(length=40), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True), _uuid("created_by", nullable=True), *_stamps(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_holding_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f("fk_holding_project_id_project"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_holding_account_id_account"), ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], name=op.f("fk_holding_created_by_app_user"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_holding")),
        )
        op.create_index(op.f("ix_holding_household_id"), "holding", ["household_id"], unique=False)
    if not insp.has_table("holding_trade"):
        op.create_table(
            "holding_trade",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("holding_id", nullable=False),
            sa.Column("trade_date", sa.Date(), nullable=False), sa.Column("kind", sa.String(length=12), nullable=False),
            sa.Column("units", sa.Numeric(24, 8), nullable=False, server_default="0"), sa.Column("amount", sa.Numeric(20, 4), nullable=False, server_default="0"),
            sa.Column("note", sa.String(length=300), nullable=True), _uuid("transaction_id", nullable=True), *_stamps(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_holding_trade_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["holding_id"], ["holding.id"], name=op.f("fk_holding_trade_holding_id_holding"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["transaction_id"], ["transaction.id"], name=op.f("fk_holding_trade_transaction_id_transaction"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_holding_trade")),
        )
        op.create_index(op.f("ix_holding_trade_household_id"), "holding_trade", ["household_id"], unique=False)
        op.create_index(op.f("ix_holding_trade_holding_id"), "holding_trade", ["holding_id"], unique=False)
    if not insp.has_table("holding_price"):
        op.create_table(
            "holding_price",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("holding_id", nullable=False),
            sa.Column("as_of", sa.Date(), nullable=False), sa.Column("price", sa.Numeric(24, 8), nullable=False), *_stamps(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_holding_price_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["holding_id"], ["holding.id"], name=op.f("fk_holding_price_holding_id_holding"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_holding_price")),
        )
        op.create_index(op.f("ix_holding_price_household_id"), "holding_price", ["household_id"], unique=False)
        op.create_index(op.f("ix_holding_price_holding_id"), "holding_price", ["holding_id"], unique=False)

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for table in TABLES:
        existing = {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": table})}
        if not existing:
            for stmt in household_scoped_policy_sql(table):
                op.execute(stmt)
        op.execute(
            f"""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO ww_app;
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_isolation ON {table};")
        op.drop_table(table)
