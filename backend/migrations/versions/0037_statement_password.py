"""a card's statement password, sealed with the household key

Revision ID: 0037_statement_password
Revises: 0036_advance_entries

A nullable column with no default: adding it reads no rows, so FORCE ROW LEVEL SECURITY on
``account`` can stay in place.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037_statement_password"
down_revision = "0036_advance_entries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("account", sa.Column("statement_password_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("account", "statement_password_enc")
