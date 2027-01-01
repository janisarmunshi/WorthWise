"""notification centre: announcements, per-person read records, the in-app channel and the person's switches

* ``announcement``: general messages sent from the authYantra console (service notices, offers). Not
  household-scoped, so no RLS; ``ww_app`` reads and writes it (the webhook stores, the inbox reads).
* ``announcement_read``: who has read which announcement, per person (``app_user``), no RLS; only the
  inbox routes touch it, always filtered on the signed-in person.
* ``notification``: the channel check allows ``inapp``; ``read_at`` records when an in-app alert was read.
* ``app_user``: ``todo_alert_inapp`` and ``subscription_alert_inapp`` (default on) and ``promo_off_at``.

Downgrade deletes in-app queue rows before the old channel check returns.

Revision ID: 0043_notification_centre
Revises: 0042_debt_reminders
Create Date: 2027-01-01
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0043_notification_centre"
down_revision = "0042_debt_reminders"
branch_labels = None
depends_on = None

USER_FLAGS = ("todo_alert_inapp", "subscription_alert_inapp")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _ts(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("announcement"):
        op.create_table(
            "announcement",
            _uuid("id", nullable=False),
            sa.Column("kind", sa.String(10), nullable=True),
            sa.Column("title", sa.String(80), nullable=True),
            sa.Column("body", sa.String(500), nullable=True),
            sa.Column("link_url", sa.String(500), nullable=True),
            sa.Column("link_label", sa.String(30), nullable=True),
            _ts("show_from", nullable=True),
            _ts("show_until", nullable=True),
            _ts("published_at", nullable=True),
            _ts("withdrawn_at", nullable=True),
            _ts("received_at", nullable=False, server_default=sa.text("now()")),
            sa.CheckConstraint(
                "withdrawn_at IS NOT NULL OR (kind IN ('service', 'promo') AND title IS NOT NULL AND body IS NOT NULL)",
                name=op.f("ck_announcement_content_present"),
            ),
            sa.CheckConstraint("kind IS NULL OR kind IN ('service', 'promo')", name=op.f("ck_announcement_kind_known")),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_announcement")),
        )
    if not insp.has_table("announcement_read"):
        op.create_table(
            "announcement_read",
            _uuid("user_id", nullable=False),
            _uuid("announcement_id", nullable=False),
            _ts("read_at", nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                    name=op.f("fk_announcement_read_user_id_app_user")),
            sa.ForeignKeyConstraint(["announcement_id"], ["announcement.id"], ondelete="CASCADE",
                                    name=op.f("fk_announcement_read_announcement_id_announcement")),
            sa.PrimaryKeyConstraint("user_id", "announcement_id", name=op.f("pk_announcement_read")),
        )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON announcement, announcement_read TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON announcement, announcement_read TO ww_system;
            END IF;
        END
        $$;
        """
    )

    op.execute("ALTER TABLE notification DROP CONSTRAINT IF EXISTS ck_notification_channel_known")
    op.create_check_constraint(op.f("ck_notification_channel_known"), "notification",
                               "channel IN ('email', 'whatsapp', 'inapp')")
    have = {c["name"] for c in insp.get_columns("notification")}
    if "read_at" not in have:
        op.add_column("notification", _ts("read_at", nullable=True))

    have = {c["name"] for c in insp.get_columns("app_user")}
    for col in USER_FLAGS:
        if col not in have:
            op.add_column("app_user", sa.Column(col, sa.Boolean(), nullable=False, server_default=sa.text("true")))
    if "promo_off_at" not in have:
        op.add_column("app_user", _ts("promo_off_at", nullable=True))


def downgrade() -> None:
    op.drop_column("app_user", "promo_off_at")
    for col in USER_FLAGS:
        op.drop_column("app_user", col)
    op.execute("ALTER TABLE notification NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM notification WHERE channel = 'inapp'")
    op.execute("ALTER TABLE notification FORCE ROW LEVEL SECURITY")
    op.drop_column("notification", "read_at")
    op.execute("ALTER TABLE notification DROP CONSTRAINT IF EXISTS ck_notification_channel_known")
    op.create_check_constraint(op.f("ck_notification_channel_known"), "notification", "channel IN ('email', 'whatsapp')")
    op.drop_table("announcement_read")
    op.drop_table("announcement")
