"""where people came from, and the system role may count entries

* ``app_user.signup_source``: the ``?src=`` of the link someone signed up from (first-party).
* ``ww_system`` (read-only, RLS-bypassing) may SELECT ``transaction`` for the sign-up report.

Revision ID: 0018_signup_source
Revises: 0017_member_invite_access
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018_signup_source"
down_revision = "0017_member_invite_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("app_user")}
    if "signup_source" not in cols:
        op.add_column("app_user", sa.Column("signup_source", sa.String(length=60), nullable=True))
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON "transaction" TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                REVOKE SELECT ON "transaction" FROM ww_system;
            END IF;
        END $$;
        """
    )
    op.drop_column("app_user", "signup_source")
