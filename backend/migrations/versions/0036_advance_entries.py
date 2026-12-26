"""advance entries: the month an advance belongs to, and the clearing entry's link to it

Revision ID: 0036_advance_entries
Revises: 0035_drop_envelope

Production runs migrations as the non-superuser table owner under FORCE ROW LEVEL SECURITY, and
adding the foreign key checks existing rows, so FORCE is lifted on ``transaction`` for that step
(inside this migration's transaction) and put back afterwards.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0036_advance_entries"
down_revision = "0035_drop_envelope"
branch_labels = None
depends_on = None


def _forced(bind) -> bool:
    return bool(
        bind.execute(sa.text("SELECT relforcerowsecurity FROM pg_class WHERE oid = 'transaction'::regclass")).scalar()
    )


def upgrade() -> None:
    forced = _forced(op.get_bind())
    if forced:
        op.execute("ALTER TABLE transaction NO FORCE ROW LEVEL SECURITY")
    op.add_column("transaction", sa.Column("advance_month", sa.Date(), nullable=True))
    op.add_column(
        "transaction",
        sa.Column(
            "advance_of_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("transaction.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_transaction_advance_of_id", "transaction", ["advance_of_id"])
    # an advance has at most one live clearing entry, even if it is posted twice at once
    op.create_index(
        "uq_transaction_live_advance",
        "transaction",
        ["advance_of_id"],
        unique=True,
        postgresql_where=sa.text("advance_of_id IS NOT NULL AND status <> 'void' AND deleted_at IS NULL"),
    )
    if forced:
        op.execute("ALTER TABLE transaction FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("uq_transaction_live_advance", table_name="transaction")
    op.drop_index("ix_transaction_advance_of_id", table_name="transaction")
    op.drop_column("transaction", "advance_of_id")
    op.drop_column("transaction", "advance_month")
