"""money-lent reminders move to the notification queue: their history comes along

* Every automatic ``lending_reminder`` row already sent or failed is copied into ``notification`` as
  history (``kind = 'lending_reminder'``), with the key the queue uses, so no stage is sent twice and the
  loan's history looks the same. Nothing is copied as waiting; prepared (manual) rows stay where they are,
  and the old rows are left untouched.
* Downgrade copies what the queue sent since back into ``lending_reminder`` (so the old sender skips those
  stages), then removes the queue's money-lent rows.

Both tables force row-level security and the migration role is not a superuser, so forcing is lifted for
the copy and put back in the same transaction (as in 0038).

Revision ID: 0040_lending_history_to_queue
Revises: 0039_notification_queue
Create Date: 2026-12-28
"""
# ruff: noqa: E501

from __future__ import annotations

from alembic import op

revision = "0040_lending_history_to_queue"
down_revision = "0039_notification_queue"
branch_labels = None
depends_on = None

TABLES = ("notification", "lending_reminder", "lending")  # lending: the downgrade checks each loan still exists

KEY = ("'lending:' || r.lending_id::text || ':' || to_char(r.for_due_on, 'YYYY-MM-DD') || ':' || r.stage || ':' "
       "|| coalesce(r.overdue_number, 0)::text || ':' || r.channel")


def _unforced(statements: list[str]) -> None:
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
    for stmt in statements:
        op.execute(stmt)
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")


def upgrade() -> None:
    _unforced([f"""
        INSERT INTO notification (id, household_id, kind, subject_id, channel, user_id, to_address, dedupe_key,
                                  for_date, stage, stage_number, send_at, status, attempts, last_error, sent_at,
                                  created_at, updated_at)
        SELECT gen_random_uuid(), r.household_id, 'lending_reminder', r.lending_id, r.channel, NULL, NULL, {KEY},
               r.for_due_on, r.stage, r.overdue_number, r.created_at, r.status, 1, NULL,  -- old error text could quote an address: not copied
              
               CASE WHEN r.status = 'sent' THEN r.created_at END, r.created_at, r.created_at
        FROM lending_reminder r
        WHERE r.how = 'auto' AND r.status IN ('sent', 'failed')
        ON CONFLICT (dedupe_key) DO NOTHING
    """])


def downgrade() -> None:
    _unforced([
        """
        INSERT INTO lending_reminder (id, household_id, lending_id, channel, how, stage, overdue_number, status,
                                      error, for_due_on, created_at, updated_at)
        SELECT gen_random_uuid(), n.household_id, n.subject_id, n.channel, 'auto', n.stage, n.stage_number,
               CASE n.status WHEN 'sending' THEN 'sent' ELSE n.status END, n.last_error, n.for_date, n.send_at, n.send_at
        FROM notification n
        WHERE n.kind = 'lending_reminder' AND n.status IN ('sent', 'sending', 'failed')
          AND n.stage IS NOT NULL AND n.for_date IS NOT NULL
          AND EXISTS (SELECT 1 FROM lending l WHERE l.id = n.subject_id)
        ON CONFLICT DO NOTHING
        """,
        "DELETE FROM notification WHERE kind = 'lending_reminder'",
    ])
