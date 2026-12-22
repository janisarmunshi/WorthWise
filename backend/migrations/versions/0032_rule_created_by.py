"""rules remember who made them, so a rule naming a hidden payee stays visible to its maker

* ``rule.created_by`` (nullable; existing rules have none and count as someone else's).

Revision ID: 0032_rule_created_by
Revises: 0031_todos
Create Date: 2026-12-22
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0032_rule_created_by"
down_revision = "0031_todos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # a database built from the models already has the column (the migration tests do this)
    if "created_by" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("rule")}:
        return
    op.add_column("rule", sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("fk_rule_created_by_app_user", "rule", "app_user", ["created_by"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_rule_created_by_app_user", "rule", type_="foreignkey")
    op.drop_column("rule", "created_by")
