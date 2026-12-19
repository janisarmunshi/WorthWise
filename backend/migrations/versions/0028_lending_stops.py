"""money lent: keep every address a borrower stopped reminders from

* ``lending.stops`` JSONB, not null, default ``{}``: ``{email: ISO time of the stop}``. A stop holds
  while the contact email is one of these addresses.
* Each existing stop moves into it, under the address it was asked from (``stopped_email``) or,
  for a stop recorded before 0026 without one, under the loan's contact email.
* ``lending.stopped_at`` and ``lending.stopped_email`` are dropped.

Downgrade puts back one stop: the one for the current contact email, otherwise the latest.

Revision ID: 0028_lending_stops
Revises: 0027_hidden_amounts_at_rest
Create Date: 2026-12-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0028_lending_stops"
down_revision = "0027_hidden_amounts_at_rest"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("lending")}


def upgrade() -> None:
    have = _columns()
    if "stops" not in have:
        op.add_column(
            "lending",
            sa.Column("stops", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        )
    if "stopped_at" in have:
        op.execute(
            """
            UPDATE lending
               SET stops = jsonb_build_object(
                       COALESCE(stopped_email, contact_email),
                       to_char(stopped_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'))
             WHERE stopped_at IS NOT NULL AND COALESCE(stopped_email, contact_email) IS NOT NULL
            """
        )
        op.drop_column("lending", "stopped_at")
    if "stopped_email" in have:
        op.drop_column("lending", "stopped_email")


def downgrade() -> None:
    have = _columns()
    if "stopped_at" not in have:
        op.add_column("lending", sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True))
    if "stopped_email" not in have:
        op.add_column("lending", sa.Column("stopped_email", sa.String(320), nullable=True))
    if "stops" in have:
        op.execute(
            """
            UPDATE lending l
               SET stopped_email = pick.email, stopped_at = pick.at
              FROM (
                    SELECT DISTINCT ON (x.id) x.id, s.key AS email,
                           (s.value #>> '{}')::timestamptz AS at
                      FROM lending x, jsonb_each(x.stops) s
                     ORDER BY x.id, (s.key = x.contact_email) DESC,
                              (s.value #>> '{}')::timestamptz DESC
                   ) pick
             WHERE l.id = pick.id
            """
        )
        op.drop_column("lending", "stops")
