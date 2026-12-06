"""the system role reads the tables the background timer scans

The timer that makes due recurring entries and loan installments looks for households with work
on the system connection (a role that bypasses row-level security). That role needs SELECT on the
tables it scans; ``ww_app`` already has the full set from the migrations that created them.

Revision ID: 0016_system_read_grants
Revises: 0015_goals
Create Date: 2026-12-06
"""

from __future__ import annotations

from alembic import op

revision = "0016_system_read_grants"
down_revision = "0015_goals"
branch_labels = None
depends_on = None

TABLES = ("recurring_entry", "loan", "loan_installment")


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON recurring_entry, loan, loan_installment TO ww_system;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                REVOKE SELECT ON recurring_entry, loan, loan_installment FROM ww_system;
            END IF;
        END $$;
        """
    )
