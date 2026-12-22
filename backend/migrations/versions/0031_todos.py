"""to-dos: folders (Only me or shared in a project), to-dos, and each person's default folder

* new ``todo_folder``, ``todo``, ``todo_pref`` (household RLS policy, ``ww_app`` grants).
* ``ww_system`` (read-only) may read them so the morning email can list what is due.

Revision ID: 0031_todos
Revises: 0030_currency_transfer
Create Date: 2026-12-22
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0031_todos"
down_revision = "0030_currency_transfer"
branch_labels = None
depends_on = None

TABLES = ("todo_folder", "todo", "todo_pref")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _fk(table: str, col: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([col], [f"{target}.id"], name=op.f(f"fk_{table}_{col}_{target}"), ondelete=ondelete)


def _stamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table("todo_folder"):
        t = "todo_folder"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("created_by", nullable=False),
            sa.Column("name", sa.String(60), nullable=False), _uuid("project_id", nullable=True), *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "created_by", "app_user", "CASCADE"),
            _fk(t, "project_id", "project", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
            sa.UniqueConstraint("household_id", "created_by", "name", name=op.f(f"uq_{t}_household_id_created_by_name")),
        )
        op.create_index(op.f("ix_todo_folder_household_id"), t, ["household_id"])
    if not insp.has_table("todo"):
        t = "todo"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("folder_id", nullable=False),
            _uuid("created_by", nullable=False),
            sa.Column("title", sa.String(200), nullable=False), sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("due_on", sa.Date(), nullable=True),
            sa.Column("due_is_month", sa.Boolean(), server_default="false", nullable=False),
            _uuid("assignee_id", nullable=True), sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
            _uuid("done_by", nullable=True), *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "folder_id", "todo_folder", "CASCADE"),
            _fk(t, "created_by", "app_user", "CASCADE"), _fk(t, "assignee_id", "app_user", "SET NULL"),
            _fk(t, "done_by", "app_user", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
        )
        op.create_index(op.f("ix_todo_folder_id"), t, ["folder_id"])
        op.create_index("ix_todo_household_id_due_on", t, ["household_id", "due_on"])
    if not insp.has_table("todo_pref"):
        t = "todo_pref"
        op.create_table(
            t,
            _uuid("id", nullable=False), _uuid("household_id", nullable=False), _uuid("user_id", nullable=False),
            _uuid("folder_id", nullable=True), *_stamps(),
            _fk(t, "household_id", "household", "CASCADE"), _fk(t, "user_id", "app_user", "CASCADE"),
            _fk(t, "folder_id", "todo_folder", "SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{t}")),
            sa.UniqueConstraint("household_id", "user_id", name=op.f(f"uq_{t}_household_id_user_id")),
        )

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for table in TABLES:
        if not {r[0] for r in bind.execute(sa.text("SELECT policyname FROM pg_policies WHERE tablename = :t"), {"t": table})}:
            for stmt in household_scoped_policy_sql(table):
                op.execute(stmt)
        op.execute(
            f"""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                    GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO ww_app;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                    GRANT SELECT ON {table} TO ww_system;
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_isolation ON {table};")
        op.drop_table(table)
