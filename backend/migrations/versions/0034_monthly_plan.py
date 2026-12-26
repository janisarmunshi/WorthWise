"""monthly plan: saved months, their lines and people's carried figures; budget carry forward

* ``plan_month``, ``plan_line``, ``plan_override`` (household RLS policy, ``ww_app`` grants when
  that role exists)
* ``budget.carry_forward``

Revision ID: 0034_monthly_plan
Revises: 0033_member_token_permissions
Create Date: 2026-12-26
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0034_monthly_plan"
down_revision = "0033_member_token_permissions"
branch_labels = None
depends_on = None

TABLES = ("plan_month", "plan_line", "plan_override")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _fks(table: str, account: bool = False) -> list:
    fks = [
        sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f(f"fk_{table}_household_id_household"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f(f"fk_{table}_project_id_project"), ondelete="CASCADE"),
    ]
    if account:
        fks.append(sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f(f"fk_{table}_account_id_account"), ondelete="CASCADE"))
    return fks


def _stamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("plan_month"):
        op.create_table(
            "plan_month",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("project_id", nullable=False),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("saved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            *_fks("plan_month"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_month")),
            sa.UniqueConstraint("project_id", "period", name="uq_plan_month_project_period"),
        )
    if not insp.has_table("plan_line"):
        op.create_table(
            "plan_line",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("project_id", nullable=False),
            sa.Column("period", sa.String(length=7), nullable=False),
            _uuid("account_id", nullable=False),
            sa.Column("original_amount", sa.Numeric(20, 4), nullable=False),
            sa.Column("amount", sa.Numeric(20, 4), nullable=False),
            sa.Column("source", sa.String(length=10), nullable=False),
            sa.Column("edited", sa.Boolean(), nullable=False, server_default=sa.false()),
            *_stamps(), *_fks("plan_line", account=True),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_line")),
            sa.UniqueConstraint("project_id", "period", "account_id", name="uq_plan_line_month_account"),
        )
    if not insp.has_table("plan_override"):
        op.create_table(
            "plan_override",
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("project_id", nullable=False),
            _uuid("account_id", nullable=False),
            sa.Column("from_period", sa.String(length=7), nullable=False),
            sa.Column("amount", sa.Numeric(20, 4), nullable=False),
            sa.Column("only_month", sa.Boolean(), nullable=False, server_default=sa.false()),
            *_stamps(), *_fks("plan_override", account=True),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_override")),
            sa.UniqueConstraint("project_id", "account_id", "from_period", "only_month", name="uq_plan_override"),
        )
    for table in TABLES:
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_household_id ON {table} (household_id)")
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_{table}_project_id ON {table} (project_id)")

    if "carry_forward" not in {c["name"] for c in insp.get_columns("budget")}:
        op.add_column("budget", sa.Column("carry_forward", sa.Boolean(), nullable=False, server_default=sa.false()))

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for table in TABLES:
        policies = {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": table})}
        if not policies:
            for stmt in household_scoped_policy_sql(table):
                op.execute(stmt)
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO ww_app;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                    GRANT SELECT ON {table} TO ww_system;
                END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    op.drop_column("budget", "carry_forward")
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_isolation ON {table};")
        op.drop_table(table)
