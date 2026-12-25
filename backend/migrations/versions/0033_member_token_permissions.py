"""Save each member's authYantra permissions for the morning email.

The email runs without a token, so it guessed a member's permissions from their role's usual list.
A role an organisation narrowed in authYantra kept its old reach in the email. Each visit now saves
the token's permissions on ``household_member.token_permissions``; the email caps the role's list
by them. Empty until a member next uses WorthWise.

Revision ID: 0033_member_token_permissions
Revises: 0032_hidden_names
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0033_member_token_permissions"
down_revision = "0032_hidden_names"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    # a database built from the models already has it (the migration tests do this)
    if "token_permissions" not in {c["name"] for c in insp.get_columns("household_member")}:
        op.add_column("household_member", sa.Column("token_permissions", postgresql.ARRAY(sa.String()), nullable=True))


def downgrade() -> None:
    op.drop_column("household_member", "token_permissions")
