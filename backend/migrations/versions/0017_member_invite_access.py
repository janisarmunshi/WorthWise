"""project access chosen before a person's first visit

* ``member_invite_access`` (household RLS policy, ``ww_app`` grants when that role exists).

Revision ID: 0017_member_invite_access
Revises: 0016_system_read_grants
Create Date: 2026-12-13
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0017_member_invite_access"
down_revision = "0016_system_read_grants"
branch_labels = None
depends_on = None

TABLE = "member_invite_access"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(TABLE):
        op.create_table(
            TABLE,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("can_view_shadow", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("project_access", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_member_invite_access_household_id_household"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_member_invite_access")),
            sa.UniqueConstraint("household_id", "email", name=op.f("uq_member_invite_access_household_id")),
        )
        op.create_index(op.f("ix_member_invite_access_household_id"), TABLE, ["household_id"], unique=False)
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    if not {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": TABLE})}:
        for stmt in household_scoped_policy_sql(TABLE):
            op.execute(stmt)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {TABLE} TO ww_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
