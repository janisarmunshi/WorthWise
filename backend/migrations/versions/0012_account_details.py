"""account details: bank, card and wallet fields on the ledger account

* ``account.details`` (JSONB, nullable): kind, bank name, masked number, IFSC, card statement and
  due days, credit limit, minimum-due percent. Nothing is updated.

Revision ID: 0012_account_details
Revises: 0011_reconciliation
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012_account_details"
down_revision = "0011_reconciliation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("account")}
    if "details" not in cols:
        op.add_column("account", sa.Column("details", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("account", "details")
