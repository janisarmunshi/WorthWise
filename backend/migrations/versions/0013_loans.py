"""loans and their installment schedules; the kind of a recurring entry

* ``loan`` and ``loan_installment`` (household RLS policies, ``ww_app`` grants when that role exists)
* ``recurring_entry.kind`` (general, subscription, bill, salary, rent)

Nothing is updated, so FORCE ROW LEVEL SECURITY never needs lifting.

Revision ID: 0013_loans
Revises: 0012_account_details
Create Date: 2026-12-06
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0013_loans"
down_revision = "0012_account_details"
branch_labels = None
depends_on = None

TABLES = ("loan", "loan_installment")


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
    if not insp.has_table("loan"):
        op.create_table(
            "loan",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("project_id", nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False), sa.Column("lender", sa.String(length=200), nullable=True),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("principal", sa.Numeric(20, 4), nullable=False), sa.Column("annual_rate", sa.Numeric(9, 4), nullable=False),
            sa.Column("tenure_months", sa.Integer(), nullable=False), sa.Column("first_due", sa.Date(), nullable=False),
            sa.Column("emi", sa.Numeric(20, 4), nullable=False),
            _uuid("loan_account_id", nullable=False), _uuid("interest_account_id", nullable=False), _uuid("pay_account_id", nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
            _uuid("created_by", nullable=True), *_stamps(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_loan_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f("fk_loan_project_id_project"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["loan_account_id"], ["account.id"], name=op.f("fk_loan_loan_account_id_account"), ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["interest_account_id"], ["account.id"], name=op.f("fk_loan_interest_account_id_account"), ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["pay_account_id"], ["account.id"], name=op.f("fk_loan_pay_account_id_account"), ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], name=op.f("fk_loan_created_by_app_user"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_loan")),
        )
        op.create_index(op.f("ix_loan_household_id"), "loan", ["household_id"], unique=False)
    if not insp.has_table("loan_installment"):
        op.create_table(
            "loan_installment",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("loan_id", nullable=False),
            sa.Column("number", sa.Integer(), nullable=False), sa.Column("due_date", sa.Date(), nullable=False),
            sa.Column("principal", sa.Numeric(20, 4), nullable=False), sa.Column("interest", sa.Numeric(20, 4), nullable=False),
            sa.Column("balance_after", sa.Numeric(20, 4), nullable=False),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="scheduled"),
            _uuid("transaction_id", nullable=True), sa.Column("last_error", sa.String(length=500), nullable=True), *_stamps(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_loan_installment_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["loan_id"], ["loan.id"], name=op.f("fk_loan_installment_loan_id_loan"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["transaction_id"], ["transaction.id"], name=op.f("fk_loan_installment_transaction_id_transaction"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_loan_installment")),
        )
        op.create_index(op.f("ix_loan_installment_household_id"), "loan_installment", ["household_id"], unique=False)
        op.create_index(op.f("ix_loan_installment_loan_id"), "loan_installment", ["loan_id"], unique=False)

    cols = {c["name"] for c in insp.get_columns("recurring_entry")}
    if "kind" not in cols:
        op.add_column("recurring_entry", sa.Column("kind", sa.String(length=20), nullable=False, server_default="general"))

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
    op.drop_column("recurring_entry", "kind")
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_isolation ON {table};")
        op.drop_table(table)
