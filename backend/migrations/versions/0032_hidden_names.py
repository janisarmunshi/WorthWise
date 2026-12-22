"""names stay with their projects: rules remember who made them, and payees remember who named them

* ``rule.created_by`` (nullable; existing rules have none and count as someone else's): a rule
  naming a payee or category hidden from someone stays visible to the person who made or last
  changed it.
* new ``payee_known`` (household RLS policy, ``ww_app`` grants): a payee used only in projects
  someone can't open, which that person has named themselves, so it answers like one they made.

Revision ID: 0032_hidden_names
Revises: 0031_todos
Create Date: 2026-12-22
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0032_hidden_names"
down_revision = "0031_todos"
branch_labels = None
depends_on = None


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    # a database built from the models already has these (the migration tests do this)
    if "created_by" not in {c["name"] for c in insp.get_columns("rule")}:
        op.add_column("rule", _uuid("created_by", nullable=True))
        op.create_foreign_key("fk_rule_created_by_app_user", "rule", "app_user", ["created_by"], ["id"], ondelete="SET NULL")
    t = "payee_known"
    if not insp.has_table(t):
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("user_id", nullable=False),
            _uuid("payee_id", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_payee_known_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], name=op.f("fk_payee_known_user_id_app_user"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["payee_id"], ["payee.id"], name=op.f("fk_payee_known_payee_id_payee"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_payee_known")),
            sa.UniqueConstraint("user_id", "payee_id", name=op.f("uq_payee_known_user_id_payee_id")),
        )
        op.create_index(op.f("ix_payee_known_household_id"), t, ["household_id"])
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    if not {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": t})}:
        for stmt in household_scoped_policy_sql(t):
            op.execute(stmt)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {t} TO ww_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("payee_known")
    op.drop_constraint("fk_rule_created_by_app_user", "rule", type_="foreignkey")
    op.drop_column("rule", "created_by")
