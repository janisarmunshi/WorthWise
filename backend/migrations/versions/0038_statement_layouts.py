"""statement layouts: where a card statement prints its totals; a card's chosen layout

* ``statement_layout`` (an organisation reads its own and shared rows, writes its own; ``ww_app``
  grants; ``ww_system`` may also INSERT and UPDATE it, only for the platform admin's share,
  decline, edit and withdraw, never DELETE)
* ``account.statement_layout_id`` with a foreign key. Adding the key checks every existing card row,
  which FORCE ROW LEVEL SECURITY refuses for the table's (non-superuser) owner, so forcing is lifted
  for that one statement and put back in the same transaction: no other session ever sees it off

Revision ID: 0038_statement_layouts
Revises: 0037_statement_password
Create Date: 2026-12-27
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, statement_layout_policy_sql

revision = "0038_statement_layouts"
down_revision = "0037_statement_password"
branch_labels = None
depends_on = None


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("statement_layout"):
        op.create_table(
            "statement_layout",
            _uuid("id", nullable=False),
            _uuid("household_id", nullable=True),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("bank", sa.String(length=80), nullable=False, server_default=""),
            sa.Column("anchors", postgresql.JSONB(), nullable=False),
            sa.Column("status", sa.String(length=10), nullable=False, server_default="private"),
            _uuid("source_id", nullable=True),
            sa.Column("admin_note", sa.String(length=300), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("offered_at", sa.DateTime(timezone=True), nullable=True),
            _uuid("created_by", nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("status IN ('private', 'offered', 'shared', 'declined', 'withdrawn')", name=op.f("ck_statement_layout_status_known")),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_statement_layout_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["source_id"], ["statement_layout.id"], name=op.f("fk_statement_layout_source_id_statement_layout"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_statement_layout")),
        )
    op.execute("CREATE INDEX IF NOT EXISTS ix_statement_layout_household_id ON statement_layout (household_id)")
    if "statement_layout_id" not in {c["name"] for c in insp.get_columns("account")}:
        op.add_column("account", _uuid("statement_layout_id", nullable=True))
        op.execute("ALTER TABLE account NO FORCE ROW LEVEL SECURITY")
        op.create_foreign_key(
            op.f("fk_account_statement_layout_id_statement_layout"), "account", "statement_layout",
            ["statement_layout_id"], ["id"], ondelete="SET NULL",
        )
        op.execute("ALTER TABLE account FORCE ROW LEVEL SECURITY")

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for stmt in statement_layout_policy_sql():
        op.execute(stmt)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON statement_layout TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT, INSERT, UPDATE ON statement_layout TO ww_system;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_account_statement_layout_id_statement_layout"), "account", type_="foreignkey")
    op.drop_column("account", "statement_layout_id")
    op.drop_table("statement_layout")
