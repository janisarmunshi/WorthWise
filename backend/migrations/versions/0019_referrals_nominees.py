"""referral links, last-seen, and nominees

* ``app_user``: ``last_seen_at``, ``referral_code`` (unique), ``referred_by_id``.
* ``nominee`` (household RLS policy, ``ww_app`` grants; ``ww_system`` may read it for the timer).

Revision ID: 0019_referrals_nominees
Revises: 0018_signup_source
Create Date: 2026-12-13
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0019_referrals_nominees"
down_revision = "0018_signup_source"
branch_labels = None
depends_on = None

TABLE = "nominee"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("app_user")}
    if "last_seen_at" not in cols:
        op.add_column("app_user", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    if "referral_code" not in cols:
        op.add_column("app_user", sa.Column("referral_code", sa.String(length=16), nullable=True))
        op.create_unique_constraint(op.f("uq_app_user_referral_code"), "app_user", ["referral_code"])
    if "referred_by_id" not in cols:
        op.add_column("app_user", _uuid("referred_by_id", nullable=True))
        op.create_foreign_key(op.f("fk_app_user_referred_by_id_app_user"), "app_user", "app_user", ["referred_by_id"], ["id"], ondelete="SET NULL")
        op.create_index(op.f("ix_app_user_referred_by_id"), "app_user", ["referred_by_id"], unique=False)

    if not sa.inspect(bind).has_table(TABLE):
        op.create_table(
            TABLE,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False),
            sa.Column("email", sa.String(length=320), nullable=False),
            _uuid("nominee_user_id", nullable=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="invited"),
            sa.Column("wait_days", sa.Integer(), nullable=False, server_default="7"),
            sa.Column("inactivity_days", sa.Integer(), nullable=True),
            sa.Column("token_hash", sa.String(length=64), nullable=True),
            sa.Column("requested_by", sa.String(length=20), nullable=True),
            sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("opens_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
            _uuid("created_by", nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_nominee_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["nominee_user_id"], ["app_user.id"], name=op.f("fk_nominee_nominee_user_id_app_user"), ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["created_by"], ["app_user.id"], name=op.f("fk_nominee_created_by_app_user"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_nominee")),
            sa.UniqueConstraint("household_id", "email", name=op.f("uq_nominee_household_id")),
            sa.UniqueConstraint("token_hash", name=op.f("uq_nominee_token_hash")),
        )
        op.create_index(op.f("ix_nominee_household_id"), TABLE, ["household_id"], unique=False)
        op.create_index(op.f("ix_nominee_nominee_user_id"), TABLE, ["nominee_user_id"], unique=False)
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
                GRANT SELECT ON {TABLE} TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {TABLE}_isolation ON {TABLE};")
    op.drop_table(TABLE)
    op.drop_index(op.f("ix_app_user_referred_by_id"), table_name="app_user")
    op.drop_constraint(op.f("fk_app_user_referred_by_id_app_user"), "app_user", type_="foreignkey")
    op.drop_column("app_user", "referred_by_id")
    op.drop_constraint(op.f("uq_app_user_referral_code"), "app_user", type_="unique")
    op.drop_column("app_user", "referral_code")
    op.drop_column("app_user", "last_seen_at")
