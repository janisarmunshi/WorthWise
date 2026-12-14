"""nominee projects: a nominee may be limited to chosen projects

* ``nominee.all_projects`` (existing nominees keep seeing everything).
* new ``nominee_project`` (household RLS policy, ``ww_app`` grants, ``ww_system`` read).

Revision ID: 0023_nominee_projects
Revises: 0022_cards_payment_account
Create Date: 2026-12-14
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0023_nominee_projects"
down_revision = "0022_cards_payment_account"
branch_labels = None
depends_on = None

T = "nominee_project"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "all_projects" not in {c["name"] for c in insp.get_columns("nominee")}:
        op.add_column("nominee", sa.Column("all_projects", sa.Boolean(), nullable=False, server_default=sa.true()))
    if not insp.has_table(T):
        op.create_table(
            T,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False),
            _uuid("nominee_id", nullable=False), _uuid("project_id", nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f(f"fk_{T}_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["nominee_id"], ["nominee.id"], name=op.f(f"fk_{T}_nominee_id_nominee"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f(f"fk_{T}_project_id_project"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{T}")),
            sa.UniqueConstraint("nominee_id", "project_id", name=op.f(f"uq_{T}_nominee_id")),
        )
        op.create_index(op.f(f"ix_{T}_nominee_id"), T, ["nominee_id"])
        op.create_index(op.f(f"ix_{T}_project_id"), T, ["project_id"])

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for stmt in household_scoped_policy_sql(T):
        op.execute(stmt)
    op.execute(
        f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {T} TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON {T} TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS {T}_isolation ON {T};")
    op.drop_table(T)
    op.drop_column("nominee", "all_projects")
