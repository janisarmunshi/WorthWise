"""bank reconciliation: statement passes and the lines ticked off in them

* ``reconciliation`` (household RLS policy, ``ww_app`` grants when that role exists)
* ``transaction_line.reconciliation_id``

Nothing is updated, so FORCE ROW LEVEL SECURITY never needs lifting.

Revision ID: 0011_reconciliation
Revises: 0010_recurring_entries
Create Date: 2026-12-06
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0011_reconciliation"
down_revision = "0010_recurring_entries"
branch_labels = None
depends_on = None

TABLE = "reconciliation"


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
            _uuid("account_id", nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("statement_date", sa.Date(), nullable=False),
            sa.Column("statement_balance", sa.Numeric(20, 4), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            _uuid("created_by", nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_reconciliation_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_reconciliation_account_id_account"), ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], name=op.f("fk_reconciliation_created_by_app_user"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_reconciliation")),
        )
        op.create_index(op.f("ix_reconciliation_household_id"), TABLE, ["household_id"], unique=False)
        op.create_index(op.f("ix_reconciliation_account_id"), TABLE, ["account_id"], unique=False)

    cols = {c["name"] for c in insp.get_columns("transaction_line")}
    if "reconciliation_id" not in cols:
        op.add_column("transaction_line", _uuid("reconciliation_id", nullable=True))
        op.create_foreign_key(
            op.f("fk_transaction_line_reconciliation_id_reconciliation"),
            "transaction_line", TABLE, ["reconciliation_id"], ["id"], ondelete="SET NULL",
        )
        op.create_index(op.f("ix_transaction_line_reconciliation_id"), "transaction_line", ["reconciliation_id"], unique=False)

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
    op.drop_index(op.f("ix_transaction_line_reconciliation_id"), table_name="transaction_line")
    op.drop_constraint(op.f("fk_transaction_line_reconciliation_id_reconciliation"), "transaction_line", type_="foreignkey")
    op.drop_column("transaction_line", "reconciliation_id")
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
