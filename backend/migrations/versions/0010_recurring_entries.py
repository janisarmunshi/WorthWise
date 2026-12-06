"""recurring entries: schedules that create transactions (salary, rent, RD instalments, bills)

* ``recurring_entry`` (household RLS policy, ``ww_app`` grants when that role exists)
* ``transaction.recurring_entry_id`` and ``transaction.recurring_due``, with a unique index so an
  occurrence of a schedule exists once

Nothing is updated, so FORCE ROW LEVEL SECURITY never needs lifting.

Revision ID: 0010_recurring_entries
Revises: 0009_reports
Create Date: 2026-12-06
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0010_recurring_entries"
down_revision = "0009_reports"
branch_labels = None
depends_on = None

TABLE = "recurring_entry"
INDEX = "uq_transaction_recurring_occurrence"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table(TABLE):
        op.create_table(
            TABLE,
            _uuid("id", nullable=False),
            _uuid("household_id", nullable=False),
            _uuid("project_id", nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            _uuid("payee_id", nullable=True),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("lines", postgresql.JSONB(), nullable=False),
            sa.Column("mode", sa.String(length=10), nullable=False, server_default="post"),
            sa.Column("frequency", sa.String(length=10), nullable=False),
            sa.Column("interval", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("start_date", sa.Date(), nullable=False),
            sa.Column("end_date", sa.Date(), nullable=True),
            sa.Column("max_count", sa.Integer(), nullable=True),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("next_index", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_due", sa.Date(), nullable=True),
            sa.Column("last_due", sa.Date(), nullable=True),
            sa.Column("generated_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            _uuid("created_by", nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_recurring_entry_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f("fk_recurring_entry_project_id_project"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["payee_id"], ["payee.id"], name=op.f("fk_recurring_entry_payee_id_payee"), ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], name=op.f("fk_recurring_entry_created_by_app_user"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_recurring_entry")),
        )
        op.create_index(op.f("ix_recurring_entry_household_id"), TABLE, ["household_id"], unique=False)
        op.create_index(op.f("ix_recurring_entry_project_id"), TABLE, ["project_id"], unique=False)
        op.create_index(op.f("ix_recurring_entry_next_due"), TABLE, ["next_due"], unique=False)

    cols = {c["name"] for c in insp.get_columns("transaction")}
    if "recurring_entry_id" not in cols:
        op.add_column("transaction", _uuid("recurring_entry_id", nullable=True))
        op.create_foreign_key(
            op.f("fk_transaction_recurring_entry_id_recurring_entry"),
            "transaction", TABLE, ["recurring_entry_id"], ["id"], ondelete="SET NULL",
        )
    if "recurring_due" not in cols:
        op.add_column("transaction", sa.Column("recurring_due", sa.Date(), nullable=True))
    op.execute(
        f'CREATE UNIQUE INDEX IF NOT EXISTS {INDEX} ON "transaction" (recurring_entry_id, recurring_due) '
        "WHERE recurring_entry_id IS NOT NULL"
    )

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    policies = {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": TABLE})}
    if not policies:
        for stmt in household_scoped_policy_sql(TABLE):
            op.execute(stmt)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {TABLE} TO ww_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {INDEX}")
    op.drop_constraint(op.f("fk_transaction_recurring_entry_id_recurring_entry"), "transaction", type_="foreignkey")
    op.drop_column("transaction", "recurring_due")
    op.drop_column("transaction", "recurring_entry_id")
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
