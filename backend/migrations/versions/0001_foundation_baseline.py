"""foundation baseline

Revision ID: 0001_foundation_baseline
Revises:
Create Date: 2026-07-21
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.rls_helpers import install_rls, uninstall_rls

revision = "0001_foundation_baseline"
down_revision = None
branch_labels = None
depends_on = None


def _enum(name: str, values: list[str]) -> postgresql.ENUM:
    return postgresql.ENUM(*values, name=name, create_type=False)


member_relationship = postgresql.ENUM(
    "owner", "family", "collaborator", name="member_relationship"
)
member_status = postgresql.ENUM("invited", "active", "suspended", name="member_status")
project_access_level = postgresql.ENUM(
    "none", "viewer", "editor", "manager", name="project_access_level"
)
account_type = postgresql.ENUM(
    "asset", "liability", "equity", "income", "expense", name="account_type"
)
normal_balance = postgresql.ENUM("debit", "credit", name="normal_balance")
entry_direction = postgresql.ENUM("debit", "credit", name="entry_direction")
split_mode = postgresql.ENUM("none", "percent", "absolute", name="split_mode")
transaction_status = postgresql.ENUM("draft", "posted", "void", name="transaction_status")


def upgrade() -> None:
    bind = op.get_bind()
    for enum_type in [
        member_relationship,
        member_status,
        project_access_level,
        account_type,
        normal_balance,
        entry_direction,
        split_mode,
        transaction_status,
    ]:
        enum_type.create(bind, checkfirst=True)

    op.create_table(
        "currency",
        sa.Column("code", sa.String(length=3), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("symbol", sa.String(length=8), nullable=True),
        sa.Column("decimals", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_currency")),
    )

    op.create_table(
        "app_user",
        sa.Column("auth_subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("email_verified", sa.Boolean(), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("avatar_url", sa.String(length=1000), nullable=True),
        sa.Column("default_household_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("default_project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("default_currency", sa.String(length=3), nullable=True),
        sa.Column("locale", sa.String(length=20), nullable=True),
        sa.Column("time_zone", sa.String(length=64), nullable=True),
        sa.Column("enter_as_tab", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_user")),
        sa.UniqueConstraint("auth_subject", name=op.f("uq_app_user_auth_subject")),
    )
    op.create_index(op.f("ix_app_user_auth_subject"), "app_user", ["auth_subject"], unique=True)
    op.create_index(op.f("ix_app_user_email"), "app_user", ["email"], unique=False)
    op.create_index(op.f("ix_app_user_phone"), "app_user", ["phone"], unique=False)

    op.create_table(
        "household",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("base_currency", sa.String(length=3), nullable=False),
        sa.Column("wrapped_dek", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_user_id"], ["app_user.id"], name=op.f("fk_household_owner_user_id_app_user"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_household")),
    )

    op.create_table(
        "project",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("color", sa.String(length=16), nullable=True),
        sa.Column("icon", sa.String(length=64), nullable=True),
        sa.Column("base_currency", sa.String(length=3), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_project_household_id_household"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_project")),
    )
    op.create_index(op.f("ix_project_household_id"), "project", ["household_id"], unique=False)

    op.create_foreign_key(
        op.f("fk_app_user_default_household_id_household"),
        "app_user",
        "household",
        ["default_household_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_app_user_default_project_id_project"),
        "app_user",
        "project",
        ["default_project_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "role",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("permissions", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_role_household_id_household"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role")),
        sa.UniqueConstraint("household_id", "name", name=op.f("uq_role_household_id")),
    )
    op.create_index(op.f("ix_role_household_id"), "role", ["household_id"], unique=False)

    op.create_table(
        "account",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("type", _enum("account_type", []), nullable=False),
        sa.Column("subtype", sa.String(length=80), nullable=True),
        sa.Column("parent_account_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("normal_balance", _enum("normal_balance", []), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("system_locked", sa.Boolean(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_account_household_id_household"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["parent_account_id"], ["account.id"], name=op.f("fk_account_parent_account_id_account"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account")),
        sa.UniqueConstraint("household_id", "code", name=op.f("uq_account_household_id")),
    )
    op.create_index(op.f("ix_account_household_id"), "account", ["household_id"], unique=False)

    op.create_table(
        "exchange_rate",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("base_currency", sa.String(length=3), nullable=False),
        sa.Column("quote_currency", sa.String(length=3), nullable=False),
        sa.Column("rate", sa.Numeric(20, 10), nullable=False),
        sa.Column("as_of_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["app_user.id"], name=op.f("fk_exchange_rate_created_by_app_user"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_exchange_rate_household_id_household"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exchange_rate")),
        sa.UniqueConstraint(
            "household_id",
            "base_currency",
            "quote_currency",
            "as_of_date",
            name="exchange_rate_unique_per_day",
        ),
    )
    op.create_index(op.f("ix_exchange_rate_as_of_date"), "exchange_rate", ["as_of_date"], unique=False)
    op.create_index(op.f("ix_exchange_rate_household_id"), "exchange_rate", ["household_id"], unique=False)

    op.create_table(
        "household_member",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("relationship_type", _enum("member_relationship", []), nullable=False),
        sa.Column("status", _enum("member_status", []), nullable=False),
        sa.Column("can_view_shadow", sa.Boolean(), nullable=False),
        sa.Column("invited_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_household_member_household_id_household"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"], ["app_user.id"], name=op.f("fk_household_member_invited_by_app_user"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["role.id"], name=op.f("fk_household_member_role_id_role"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_household_member_user_id_app_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_household_member")),
        sa.UniqueConstraint("household_id", "user_id", name=op.f("uq_household_member_household_id")),
    )
    op.create_index(op.f("ix_household_member_household_id"), "household_member", ["household_id"], unique=False)
    op.create_index(op.f("ix_household_member_user_id"), "household_member", ["user_id"], unique=False)

    op.create_table(
        "member_project_access",
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("access_level", _enum("project_access_level", []), nullable=False),
        sa.Column("can_view_shadow", sa.Boolean(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["member_id"], ["household_member.id"], name=op.f("fk_member_project_access_member_id_household_member"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_member_project_access_project_id_project"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_member_project_access")),
        sa.UniqueConstraint("member_id", "project_id", name=op.f("uq_member_project_access_member_id")),
    )
    op.create_index(op.f("ix_member_project_access_member_id"), "member_project_access", ["member_id"], unique=False)
    op.create_index(op.f("ix_member_project_access_project_id"), "member_project_access", ["project_id"], unique=False)

    op.create_table(
        "account_project_visibility",
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["account.id"], name=op.f("fk_account_project_visibility_account_id_account"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_account_project_visibility_project_id_project"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_project_visibility")),
        sa.UniqueConstraint("account_id", "project_id", name=op.f("uq_account_project_visibility_account_id")),
    )
    op.create_index(op.f("ix_account_project_visibility_account_id"), "account_project_visibility", ["account_id"], unique=False)
    op.create_index(op.f("ix_account_project_visibility_project_id"), "account_project_visibility", ["project_id"], unique=False)

    op.create_table(
        "transaction",
        sa.Column("household_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("counterparty", sa.String(length=200), nullable=True),
        sa.Column("reference_no", sa.String(length=100), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("fx_rate_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", _enum("transaction_status", []), nullable=False),
        sa.Column("entered_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("attachment_url", sa.String(length=1000), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["entered_by"], ["app_user.id"], name=op.f("fk_transaction_entered_by_app_user"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["fx_rate_id"], ["exchange_rate.id"], name=op.f("fk_transaction_fx_rate_id_exchange_rate"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["household_id"], ["household.id"], name=op.f("fk_transaction_household_id_household"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["project.id"], name=op.f("fk_transaction_project_id_project"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction")),
    )
    op.create_index(op.f("ix_transaction_date"), "transaction", ["date"], unique=False)
    op.create_index(op.f("ix_transaction_household_id"), "transaction", ["household_id"], unique=False)
    op.create_index(op.f("ix_transaction_project_id"), "transaction", ["project_id"], unique=False)
    op.create_index(op.f("ix_transaction_status"), "transaction", ["status"], unique=False)

    op.create_table(
        "transaction_line",
        sa.Column("transaction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("direction", _enum("entry_direction", []), nullable=False),
        sa.Column("amount", sa.Numeric(20, 4), nullable=False),
        sa.Column("split_mode", _enum("split_mode", []), nullable=False),
        sa.Column("primary_amount", sa.Numeric(20, 4), nullable=False),
        sa.Column("shadow_amount", sa.Numeric(20, 4), nullable=False),
        sa.Column("memo", sa.String(length=500), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "amount >= 0 AND primary_amount >= 0 AND shadow_amount >= 0",
            name=op.f("ck_transaction_line_amounts_non_negative"),
        ),
        sa.CheckConstraint(
            "primary_amount + shadow_amount = amount",
            name=op.f("ck_transaction_line_split_sums_to_amount"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["account.id"], name=op.f("fk_transaction_line_account_id_account"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["transaction.id"], name=op.f("fk_transaction_line_transaction_id_transaction"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction_line")),
    )
    op.create_index(op.f("ix_transaction_line_account_id"), "transaction_line", ["account_id"], unique=False)
    op.create_index(op.f("ix_transaction_line_transaction_id"), "transaction_line", ["transaction_id"], unique=False)

    install_rls()


def downgrade() -> None:
    uninstall_rls()

    op.drop_index(op.f("ix_transaction_line_transaction_id"), table_name="transaction_line")
    op.drop_index(op.f("ix_transaction_line_account_id"), table_name="transaction_line")
    op.drop_table("transaction_line")
    op.drop_index(op.f("ix_transaction_status"), table_name="transaction")
    op.drop_index(op.f("ix_transaction_project_id"), table_name="transaction")
    op.drop_index(op.f("ix_transaction_household_id"), table_name="transaction")
    op.drop_index(op.f("ix_transaction_date"), table_name="transaction")
    op.drop_table("transaction")
    op.drop_index(op.f("ix_account_project_visibility_project_id"), table_name="account_project_visibility")
    op.drop_index(op.f("ix_account_project_visibility_account_id"), table_name="account_project_visibility")
    op.drop_table("account_project_visibility")
    op.drop_index(op.f("ix_member_project_access_project_id"), table_name="member_project_access")
    op.drop_index(op.f("ix_member_project_access_member_id"), table_name="member_project_access")
    op.drop_table("member_project_access")
    op.drop_index(op.f("ix_household_member_user_id"), table_name="household_member")
    op.drop_index(op.f("ix_household_member_household_id"), table_name="household_member")
    op.drop_table("household_member")
    op.drop_index(op.f("ix_exchange_rate_household_id"), table_name="exchange_rate")
    op.drop_index(op.f("ix_exchange_rate_as_of_date"), table_name="exchange_rate")
    op.drop_table("exchange_rate")
    op.drop_index(op.f("ix_account_household_id"), table_name="account")
    op.drop_table("account")
    op.drop_index(op.f("ix_role_household_id"), table_name="role")
    op.drop_table("role")
    op.drop_constraint(op.f("fk_app_user_default_project_id_project"), "app_user", type_="foreignkey")
    op.drop_constraint(op.f("fk_app_user_default_household_id_household"), "app_user", type_="foreignkey")
    op.drop_index(op.f("ix_project_household_id"), table_name="project")
    op.drop_table("project")
    op.drop_table("household")
    op.drop_index(op.f("ix_app_user_phone"), table_name="app_user")
    op.drop_index(op.f("ix_app_user_email"), table_name="app_user")
    op.drop_index(op.f("ix_app_user_auth_subject"), table_name="app_user")
    op.drop_table("app_user")
    op.drop_table("currency")

    bind = op.get_bind()
    for enum_type in [
        transaction_status,
        split_mode,
        entry_direction,
        normal_balance,
        account_type,
        project_access_level,
        member_status,
        member_relationship,
    ]:
        enum_type.drop(bind, checkfirst=True)
