"""household_member.org_role (authYantra org role mirrored from the access token)

Guarded like 0003/0004: added only when absent (production built via ``create_all`` may already
have it), recorded in ``_ww_migration_created`` so ``downgrade()`` drops only what this revision
created.

Revision ID: 0005_member_org_role
Revises: 0004_central_iam
Create Date: 2026-10-17
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_member_org_role"
down_revision = "0004_central_iam"
branch_labels = None
depends_on = None

MARKER = "_ww_migration_created"
OBJ = "column:household_member.org_role"


def upgrade() -> None:
    bind = op.get_bind()
    op.execute(f"CREATE TABLE IF NOT EXISTS {MARKER} (revision text NOT NULL, object text NOT NULL)")
    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    cols = {c["name"] for c in sa.inspect(bind).get_columns("household_member")}
    if "org_role" not in cols:
        op.add_column("household_member", sa.Column("org_role", sa.String(length=32), nullable=True))
        bind.execute(
            sa.text(f"INSERT INTO {MARKER} (revision, object) VALUES (:r, :o)"),
            {"r": revision, "o": OBJ},
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table(MARKER):
        return
    created = {
        r[0]
        for r in bind.execute(
            sa.text(f"SELECT object FROM {MARKER} WHERE revision = :r"), {"r": revision}
        )
    }
    if OBJ in created:
        op.drop_column("household_member", "org_role")
    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    if bind.execute(sa.text(f"SELECT count(*) FROM {MARKER}")).scalar_one() == 0:
        op.drop_table(MARKER)
