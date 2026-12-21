"""fixed and recurring deposits: terms on the holding, a schedule of expected events

* ``holding``: ``deposit_ref``, ``start_date``, ``maturity_date``, ``schedule_from``, ``rate``,
  ``compounding``, ``interest_mode``, ``instalment``, ``pay_account_id``, ``renewed_from_id``, ``closed_on``.
* new ``deposit_event`` (household RLS policy, ``ww_app`` grants).
* ``ww_system`` (read-only) may read ``deposit_event`` so the daily timer can find the households with
  something due.

Revision ID: 0029_deposits
Revises: 0028_lending_stops
Create Date: 2026-12-20
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0029_deposits"
down_revision = "0028_lending_stops"
branch_labels = None
depends_on = None

TABLE = "deposit_event"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _fk(table: str, col: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([col], [f"{target}.id"], name=op.f(f"fk_{table}_{col}_{target}"), ondelete=ondelete)


def _columns() -> list[sa.Column]:
    return [
        sa.Column("deposit_ref", sa.String(200), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("maturity_date", sa.Date(), nullable=True),
        sa.Column("schedule_from", sa.Date(), nullable=True),
        sa.Column("rate", sa.Numeric(7, 3), nullable=True),
        sa.Column("compounding", sa.String(12), nullable=True),
        sa.Column("interest_mode", sa.String(16), nullable=True),
        sa.Column("instalment", sa.Numeric(20, 4), nullable=True),
        _uuid("pay_account_id", nullable=True),
        _uuid("renewed_from_id", nullable=True),
        sa.Column("closed_on", sa.Date(), nullable=True),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    have = {c["name"] for c in insp.get_columns("holding")}
    for col in _columns():
        if col.name not in have:
            op.add_column("holding", col)
    if "pay_account_id" not in have:
        op.create_foreign_key(op.f("fk_holding_pay_account_id_account"), "holding", "account", ["pay_account_id"], ["id"], ondelete="SET NULL")
    if "renewed_from_id" not in have:
        op.create_foreign_key(op.f("fk_holding_renewed_from_id_holding"), "holding", "holding", ["renewed_from_id"], ["id"], ondelete="SET NULL")

    if not insp.has_table(TABLE):
        t = TABLE
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("holding_id", nullable=False),
            sa.Column("kind", sa.String(12), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column("expected", sa.Numeric(20, 4), nullable=False),
            sa.Column("status", sa.String(10), nullable=False, server_default="waiting"),
            sa.Column("amount", sa.Numeric(20, 4), nullable=True),
            sa.Column("tds", sa.Numeric(20, 4), nullable=True),
            _uuid("transaction_id", nullable=True), _uuid("trade_id", nullable=True),
            sa.Column("last_error", sa.String(500), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "holding_id", "holding", "CASCADE"),
            _fk(t, "transaction_id", "transaction", "SET NULL"), _fk(t, "trade_id", "holding_trade", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index("ix_deposit_event_holding_id_due_date", t, ["holding_id", "due_date"])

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
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON {TABLE} TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
    op.drop_constraint(op.f("fk_holding_renewed_from_id_holding"), "holding", type_="foreignkey")
    op.drop_constraint(op.f("fk_holding_pay_account_id_account"), "holding", type_="foreignkey")
    for col in reversed(_columns()):
        op.drop_column("holding", col.name)
