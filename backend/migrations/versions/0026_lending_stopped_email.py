"""money lent: remember which address a borrower's stop belongs to

* ``lending.stopped_email`` String(320), nullable: the contact email when the borrower stopped
  reminders. The stop applies while the contact email is still that address (or when it is null,
  for stops recorded before this column existed).

Revision ID: 0026_lending_stopped_email
Revises: 0025_lending_contacts_reminders
Create Date: 2026-12-14
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0026_lending_stopped_email"
down_revision = "0025_lending_contacts_reminders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("lending")}
    if "stopped_email" not in have:
        op.add_column("lending", sa.Column("stopped_email", sa.String(320), nullable=True))


def downgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("lending")}
    if "stopped_email" in have:
        op.drop_column("lending", "stopped_email")
