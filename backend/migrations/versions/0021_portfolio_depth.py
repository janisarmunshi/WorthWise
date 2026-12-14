"""portfolio depth: depreciation, price sources, nominee per asset, documents, money lent

* ``holding``: ``depreciation_rate``, ``nominee_name``, ``price_source``.
* ``holding_price``: ``source`` ("feed" when fetched automatically).
* new ``holding_document``, ``lending``, ``lending_entry`` (household RLS policy, ``ww_app`` grants).
* ``ww_system`` (read-only) may read ``holding`` so the daily price feed knows which codes to fetch.

Revision ID: 0021_portfolio_depth
Revises: 0020_reminders
Create Date: 2026-12-14
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0021_portfolio_depth"
down_revision = "0020_reminders"
branch_labels = None
depends_on = None

NEW = ("holding_document", "lending", "lending_entry")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _fk(table: str, col: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([col], [f"{target}.id"], name=op.f(f"fk_{table}_{col}_{target}"), ondelete=ondelete)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    have = {c["name"] for c in insp.get_columns("holding")}
    if "depreciation_rate" not in have:
        op.add_column("holding", sa.Column("depreciation_rate", sa.Numeric(6, 3), nullable=True))
    if "nominee_name" not in have:
        op.add_column("holding", sa.Column("nominee_name", sa.String(200), nullable=True))
    if "price_source" not in have:
        op.add_column("holding", sa.Column("price_source", sa.String(20), nullable=True))
    if "source" not in {c["name"] for c in insp.get_columns("holding_price")}:
        op.add_column("holding_price", sa.Column("source", sa.String(20), nullable=True))

    if not insp.has_table("holding_document"):
        t = "holding_document"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("holding_id", nullable=False),
            sa.Column("storage_key", sa.String(300), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("content_type", sa.String(100), nullable=False),
            sa.Column("size", sa.Integer(), nullable=False),
            _uuid("created_by", nullable=True),
            *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "holding_id", "holding", "CASCADE"),
            _fk(t, "created_by", "app_user", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index(op.f(f"ix_{t}_holding_id"), t, ["holding_id"])
    if not insp.has_table("lending"):
        t = "lending"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("project_id", nullable=False),
            _uuid("account_id", nullable=False),
            sa.Column("person", sa.String(200), nullable=False),
            sa.Column("currency", sa.String(3), nullable=False),
            sa.Column("lent_on", sa.Date(), nullable=False),
            sa.Column("due_on", sa.Date(), nullable=True),
            sa.Column("interest_rate", sa.Numeric(6, 3), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            _uuid("created_by", nullable=True),
            *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "project_id", "project", "CASCADE"),
            _fk(t, "account_id", "account", "RESTRICT"), _fk(t, "created_by", "app_user", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index(op.f(f"ix_{t}_household_id"), t, ["household_id"])
    if not insp.has_table("lending_entry"):
        t = "lending_entry"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("lending_id", nullable=False),
            sa.Column("entry_date", sa.Date(), nullable=False),
            sa.Column("kind", sa.String(12), nullable=False),
            sa.Column("principal", sa.Numeric(20, 4), nullable=False, server_default="0"),
            sa.Column("interest", sa.Numeric(20, 4), nullable=False, server_default="0"),
            sa.Column("note", sa.String(300), nullable=True),
            _uuid("transaction_id", nullable=True),
            *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "lending_id", "lending", "CASCADE"),
            _fk(t, "transaction_id", "transaction", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index(op.f(f"ix_{t}_lending_id"), t, ["lending_id"])

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for t in NEW:
        if not {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": t})}:
            for stmt in household_scoped_policy_sql(t):
                op.execute(stmt)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {", ".join(NEW)} TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON holding TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for t in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS {t}_isolation ON {t};")
        op.drop_table(t)
    op.drop_column("holding_price", "source")
    for c in ("price_source", "nominee_name", "depreciation_rate"):
        op.drop_column("holding", c)
