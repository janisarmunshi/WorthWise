"""nominees the owner has not told yet: ``nominee.notified_at``

Null means the owner chose not to email the nominee; WorthWise tells them only once the owner has been
away for the nomination's inactivity period. Every existing nominee was emailed when named, so they get
``notified_at = created_at``.

Revision ID: 0024_nominee_notified
Revises: 0023_nominee_projects
Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0024_nominee_notified"
down_revision = "0023_nominee_projects"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # a database whose schema is already ahead of the chain may have the column
    columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("nominee")}
    if "notified_at" not in columns:
        op.add_column("nominee", sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE nominee SET notified_at = created_at WHERE notified_at IS NULL")


def downgrade() -> None:
    op.drop_column("nominee", "notified_at")
