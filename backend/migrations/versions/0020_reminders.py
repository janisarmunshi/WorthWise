"""email reminders of upcoming bills and instalments

* ``reminder_pref`` (household RLS policy, ``ww_app`` grants).
* ``ww_system`` (read-only) may read what the daily digest needs: ``reminder_pref``, ``project``,
  ``member_project_access``.

Revision ID: 0020_reminders
Revises: 0019_referrals_nominees
Create Date: 2026-12-14
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0020_reminders"
down_revision = "0019_referrals_nominees"
branch_labels = None
depends_on = None

TABLE = "reminder_pref"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(TABLE):
        op.create_table(
            TABLE,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("user_id", nullable=False),
            sa.Column("days_before", sa.Integer(), nullable=True),
            sa.Column("last_sent_on", sa.Date(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_reminder_pref_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], name=op.f("fk_reminder_pref_user_id_app_user"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_reminder_pref")),
            sa.UniqueConstraint("household_id", "user_id", name=op.f("uq_reminder_pref_household_id")),
        )
        op.create_index(op.f("ix_reminder_pref_household_id"), TABLE, ["household_id"], unique=False)
        op.create_index(op.f("ix_reminder_pref_user_id"), TABLE, ["user_id"], unique=False)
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
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON {TABLE}, project, member_project_access TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
