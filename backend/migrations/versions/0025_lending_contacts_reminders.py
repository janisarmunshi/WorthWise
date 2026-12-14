"""money lent: borrower contacts, proof documents and reminders

* ``lending``: ``contact_phone``, ``contact_email``, ``reminder_mode`` (default ``manual``),
  ``borrower_link_version``, ``stopped_at``, ``whatsapp_consent_at``.
* new ``lending_document`` and ``lending_reminder`` (household RLS policy, ``ww_app`` grants).
* a partial unique index so an automatic reminder for one stage goes out once.
* ``ww_system`` (read-only) may read what the reminder timer needs.

Revision ID: 0025_lending_contacts_reminders
Revises: 0024_nominee_notified
Create Date: 2026-12-14
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0025_lending_contacts_reminders"
down_revision = "0024_nominee_notified"
branch_labels = None
depends_on = None

NEW = ("lending_document", "lending_reminder")
UNIQUE_AUTO = "uq_lending_reminder_auto_stage"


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
    have = {c["name"] for c in insp.get_columns("lending")}
    columns = [
        sa.Column("contact_phone", sa.String(20), nullable=True),
        sa.Column("contact_email", sa.String(320), nullable=True),
        sa.Column("reminder_mode", sa.String(10), nullable=False, server_default="manual"),
        sa.Column("borrower_link_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("whatsapp_consent_at", sa.DateTime(timezone=True), nullable=True),
    ]
    for col in columns:
        if col.name not in have:
            op.add_column("lending", col)

    if not insp.has_table("lending_document"):
        t = "lending_document"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("lending_id", nullable=False),
            sa.Column("storage_key", sa.String(300), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("content_type", sa.String(100), nullable=False),
            sa.Column("size", sa.Integer(), nullable=False),
            _uuid("created_by", nullable=True),
            *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "lending_id", "lending", "CASCADE"),
            _fk(t, "created_by", "app_user", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index(op.f(f"ix_{t}_lending_id"), t, ["lending_id"])
    if not insp.has_table("lending_reminder"):
        t = "lending_reminder"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("lending_id", nullable=False),
            sa.Column("channel", sa.String(10), nullable=False),
            sa.Column("how", sa.String(10), nullable=False),
            sa.Column("stage", sa.String(10), nullable=False),
            sa.Column("overdue_number", sa.SmallInteger(), nullable=True),
            sa.Column("status", sa.String(10), nullable=False),
            sa.Column("error", sa.String(300), nullable=True),
            sa.Column("for_due_on", sa.Date(), nullable=False),
            *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "lending_id", "lending", "CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index(op.f(f"ix_{t}_lending_id"), t, ["lending_id"])
        # coalesce so a NULL overdue_number still collides
        op.execute(
            f"CREATE UNIQUE INDEX {UNIQUE_AUTO} ON lending_reminder "
            "(lending_id, channel, stage, coalesce(overdue_number, 0), for_due_on) WHERE how = 'auto'"
        )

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
                GRANT SELECT ON lending, lending_entry, lending_reminder, app_user TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                REVOKE SELECT ON lending_reminder FROM ww_system;
            END IF;
        END $$;
        """
    )
    for t in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS {t}_isolation ON {t};")
        op.drop_table(t)  # also drops the partial unique index
    for c in ("whatsapp_consent_at", "stopped_at", "borrower_link_version", "reminder_mode", "contact_email", "contact_phone"):
        op.drop_column("lending", c)
