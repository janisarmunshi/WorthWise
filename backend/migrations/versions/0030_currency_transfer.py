"""transfers between currencies: link two entries, and find the system accounts by key

* ``transaction.transfer_id``: the same value on both halves of a transfer; one half per currency.
* ``account.system_key``: names an account the app itself posts to (one per household and key).

Both are empty for everything that exists. Downgrade drops them; the entries stay, unlinked.
Upgrading again does not bring the links back, so save both columns before a downgrade if any
transfer has been entered.

Revision ID: 0030_currency_transfer
Revises: 0029_deposits
Create Date: 2026-12-21
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0030_currency_transfer"
down_revision = "0029_deposits"
branch_labels = None
depends_on = None

TRANSFER_INDEX = "uq_transaction_transfer_currency"
KEY_INDEX = "uq_account_system_key"


def _have(table: str) -> tuple[set[str], set[str]]:
    insp = sa.inspect(op.get_bind())
    return (
        {c["name"] for c in insp.get_columns(table)},
        {i["name"] for i in insp.get_indexes(table)},
    )


def upgrade() -> None:
    columns, indexes = _have("transaction")
    if "transfer_id" not in columns:
        op.add_column(
            "transaction", sa.Column("transfer_id", postgresql.UUID(as_uuid=True), nullable=True)
        )
    if TRANSFER_INDEX not in indexes:
        op.create_index(
            TRANSFER_INDEX, "transaction", ["transfer_id", "currency"], unique=True,
            postgresql_where=sa.text("transfer_id IS NOT NULL"),
        )
    columns, indexes = _have("account")
    if "system_key" not in columns:
        op.add_column("account", sa.Column("system_key", sa.String(40), nullable=True))
    if KEY_INDEX not in indexes:
        op.create_index(
            KEY_INDEX, "account", ["household_id", "system_key"], unique=True,
            postgresql_where=sa.text("system_key IS NOT NULL"),
        )


def downgrade() -> None:
    columns, indexes = _have("account")
    if KEY_INDEX in indexes:
        op.drop_index(KEY_INDEX, table_name="account")
    if "system_key" in columns:
        op.drop_column("account", "system_key")
    columns, indexes = _have("transaction")
    if TRANSFER_INDEX in indexes:
        op.drop_index(TRANSFER_INDEX, table_name="transaction")
    if "transfer_id" in columns:
        op.drop_column("transaction", "transfer_id")
