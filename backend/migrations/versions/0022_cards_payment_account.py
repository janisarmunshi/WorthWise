"""credit cards are payment accounts: flag the seeded "Credit Cards" heading

``account.is_cash`` on a liability now means "card or overdraft": auditors (journal entries
only) cannot post to it, as with cash and bank. Reports still count only asset accounts as cash.

Revision ID: 0022_cards_payment_account
Revises: 0021_portfolio_depth
Create Date: 2026-12-14
"""

from __future__ import annotations

from alembic import op

revision = "0022_cards_payment_account"
down_revision = "0021_portfolio_depth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE account SET is_cash = true WHERE code = '2100' AND type = 'liability'"
    )


def downgrade() -> None:
    op.execute("UPDATE account SET is_cash = false WHERE type = 'liability'")
