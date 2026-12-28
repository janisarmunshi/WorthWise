"""subscription alerts: "Assigned to" on repeating entries, and each person's switches

* ``recurring_entry.assignee_id``: the member a subscription is assigned to (cleared when they are
  deleted). Adding the reference checks existing rows, which FORCE ROW LEVEL SECURITY refuses for the
  table's (non-superuser) owner, so forcing is lifted for that statement only (as in 0038).
* ``app_user.subscription_alert_email`` / ``subscription_alert_whatsapp``, on by default.

Revision ID: 0041_subscription_alerts
Revises: 0040_lending_history_to_queue
Create Date: 2026-12-28
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0041_subscription_alerts"
down_revision = "0040_lending_history_to_queue"
branch_labels = None
depends_on = None

FK = "fk_recurring_entry_assignee_id_app_user"
USER_COLUMNS = ("subscription_alert_email", "subscription_alert_whatsapp")


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "assignee_id" not in {c["name"] for c in insp.get_columns("recurring_entry")}:
        op.add_column("recurring_entry", sa.Column("assignee_id", postgresql.UUID(as_uuid=True), nullable=True))
        op.execute("ALTER TABLE recurring_entry NO FORCE ROW LEVEL SECURITY")
        op.create_foreign_key(FK, "recurring_entry", "app_user", ["assignee_id"], ["id"], ondelete="SET NULL")
        op.execute("ALTER TABLE recurring_entry FORCE ROW LEVEL SECURITY")
    have = {c["name"] for c in insp.get_columns("app_user")}
    for name in USER_COLUMNS:
        if name not in have:
            op.add_column("app_user", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    have = {c["name"] for c in insp.get_columns("app_user")}
    for name in USER_COLUMNS:
        if name in have:
            op.drop_column("app_user", name)
    if "assignee_id" in {c["name"] for c in insp.get_columns("recurring_entry")}:
        op.drop_column("recurring_entry", "assignee_id")
