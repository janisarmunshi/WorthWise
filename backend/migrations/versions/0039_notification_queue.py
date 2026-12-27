"""notification queue: one row per automated message, and each person's alert settings

* ``notification`` (household-scoped, forced RLS; ``ww_app`` reads and writes it inside one
  organisation; ``ww_system`` may only SELECT it, to find rows that are due). No message text.
* ``app_user``: ``whatsapp_number``, ``whatsapp_opt_in_at``, ``todo_alert_email``,
  ``todo_alert_whatsapp``

Revision ID: 0039_notification_queue
Revises: 0038_statement_layouts
Create Date: 2026-12-27
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0039_notification_queue"
down_revision = "0038_statement_layouts"
branch_labels = None
depends_on = None

USER_COLUMNS = ("whatsapp_number", "whatsapp_opt_in_at", "todo_alert_email", "todo_alert_whatsapp")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("notification"):
        op.create_table(
            "notification",
            _uuid("id", nullable=False),
            _uuid("household_id", nullable=False),
            sa.Column("kind", sa.String(length=30), nullable=False),
            _uuid("subject_id", nullable=False),
            sa.Column("channel", sa.String(length=10), nullable=False),
            _uuid("user_id", nullable=True),
            sa.Column("to_address", sa.String(length=320), nullable=True),
            sa.Column("dedupe_key", sa.String(length=200), nullable=False),
            sa.Column("for_date", sa.Date(), nullable=True),
            sa.Column("stage", sa.String(length=10), nullable=True),
            sa.Column("stage_number", sa.SmallInteger(), nullable=True),
            sa.Column("send_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("status", sa.String(length=10), nullable=False, server_default="queued"),
            sa.Column("attempts", sa.SmallInteger(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.String(length=300), nullable=True),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed', 'cancelled')", name=op.f("ck_notification_status_known")),
            sa.CheckConstraint("channel IN ('email', 'whatsapp')", name=op.f("ck_notification_channel_known")),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_notification_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], name=op.f("fk_notification_user_id_app_user"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_notification")),
            sa.UniqueConstraint("dedupe_key", name=op.f("uq_notification_dedupe_key")),
        )
    op.execute("CREATE INDEX IF NOT EXISTS ix_notification_household_id ON notification (household_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_notification_due ON notification (send_at) WHERE status = 'queued'")
    op.execute("CREATE INDEX IF NOT EXISTS ix_notification_subject ON notification (kind, subject_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_notification_created_at ON notification (created_at)")

    have = {c["name"] for c in insp.get_columns("app_user")}
    if "whatsapp_number" not in have:
        op.add_column("app_user", sa.Column("whatsapp_number", sa.String(length=20), nullable=True))
    if "whatsapp_opt_in_at" not in have:
        op.add_column("app_user", sa.Column("whatsapp_opt_in_at", sa.DateTime(timezone=True), nullable=True))
    if "todo_alert_email" not in have:
        op.add_column("app_user", sa.Column("todo_alert_email", sa.Boolean(), nullable=False, server_default=sa.true()))
    if "todo_alert_whatsapp" not in have:
        op.add_column("app_user", sa.Column("todo_alert_whatsapp", sa.Boolean(), nullable=False, server_default=sa.true()))

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for stmt in household_scoped_policy_sql("notification"):
        op.execute(stmt)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON notification TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON notification TO ww_system;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for col in USER_COLUMNS:
        op.drop_column("app_user", col)
    op.drop_table("notification")
