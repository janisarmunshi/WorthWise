"""Zakat Manager foundation: the person's switch, their Zakat settings, private asset cards and audit trail

* ``app_user.zakat_enabled`` (default off) and ``zakat_enabled_at`` (first time switched on).
* ``zakat_settings``: one row per person per organisation (rule set, calendar, local offset, intended Hijri
  anniversary, currency, reminder choices used from release 4).
* ``zakat_card``: one person's private Zakat details on one holding, account or Money lent record (exactly one
  target), so two family members can each keep their own share of the same asset.
* ``zakat_audit``: that person's own append-only history of Zakat changes (not the shared ``audit_log``).

All three are household-scoped with FORCE RLS; privacy between people is enforced in the app (a nominee's
RLS user is the owner). ``ww_system`` reads all three (to find a deleted account's rows in every organization,
audit-only ones included; reminders later).

Revision ID: 0044_zakat_foundation
Revises: 0043_notification_centre
Create Date: 2027-01-02
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0044_zakat_foundation"
down_revision = "0043_notification_centre"
branch_labels = None
depends_on = None

NEW_TABLES = ("zakat_settings", "zakat_card", "zakat_audit")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _ts(name: str, **kw) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def _owner_cols(table: str) -> list:
    return [
        _uuid("id", nullable=False),
        _uuid("household_id", nullable=False),
        _uuid("user_id", nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["household.id"], ondelete="CASCADE", name=op.f(f"fk_{table}_household_id_household")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE", name=op.f(f"fk_{table}_user_id_app_user")),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _stamps() -> list:
    return [
        _ts("created_at", nullable=False, server_default=sa.text("now()")),
        _ts("updated_at", nullable=False, server_default=sa.text("now()")),
    ]


def _create_settings() -> None:
    op.create_table(
        "zakat_settings",
        *_owner_cols("zakat_settings"),
        sa.Column("rule_set", sa.String(10), nullable=True),
        sa.Column("calendar", sa.String(12), nullable=False, server_default="umm_al_qura"),
        sa.Column("day_offset", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("anniversary_month", sa.SmallInteger(), nullable=True),
        sa.Column("anniversary_day", sa.SmallInteger(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("nisab_basis", sa.String(6), nullable=True),
        sa.Column("debt_rule", sa.String(16), nullable=True),
        sa.Column("remind_days", postgresql.ARRAY(sa.SmallInteger()), nullable=False, server_default=sa.text("'{7,0}'")),
        sa.Column("remind_email", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("remind_inapp", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("ramadan_reminder", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        *_stamps(),
        sa.UniqueConstraint("household_id", "user_id", name=op.f("uq_zakat_settings_household_id_user_id")),
        sa.CheckConstraint("rule_set IS NULL OR rule_set IN ('hanafi', 'maliki', 'shafii', 'hanbali', 'custom')", name=op.f("ck_zakat_settings_rule_set_known")),
        sa.CheckConstraint("calendar IN ('umm_al_qura', 'tabular')", name=op.f("ck_zakat_settings_calendar_known")),
        sa.CheckConstraint("day_offset BETWEEN -2 AND 2", name=op.f("ck_zakat_settings_day_offset_range")),
        sa.CheckConstraint(
            "(anniversary_month IS NULL AND anniversary_day IS NULL) OR "
            "(anniversary_month BETWEEN 1 AND 12 AND anniversary_day BETWEEN 1 AND 30)",
            name=op.f("ck_zakat_settings_anniversary_valid"),
        ),
        sa.CheckConstraint("nisab_basis IS NULL OR nisab_basis IN ('gold', 'silver')", name=op.f("ck_zakat_settings_nisab_basis_known")),
        sa.CheckConstraint("debt_rule IS NULL OR debt_rule IN ('all', 'next_12_months', 'due_now')", name=op.f("ck_zakat_settings_debt_rule_known")),
        sa.CheckConstraint("remind_days <@ ARRAY[30, 14, 7, 0]::smallint[]", name=op.f("ck_zakat_settings_remind_days_known")),
    )


def _create_card() -> None:
    op.create_table(
        "zakat_card",
        *_owner_cols("zakat_card"),
        _uuid("holding_id", nullable=True),
        _uuid("account_id", nullable=True),
        _uuid("lending_id", nullable=True),
        sa.Column("metal", sa.String(6), nullable=True),
        sa.Column("usage", sa.String(12), nullable=True),
        sa.Column("detail", sa.String(20), nullable=True),
        sa.Column("form", sa.String(12), nullable=True),
        sa.Column("share_pct", sa.Numeric(5, 2), nullable=False, server_default="100"),
        sa.Column("weight_g", sa.Numeric(14, 4), nullable=True),
        sa.Column("purity", sa.String(8), nullable=True),
        sa.Column("purity_fraction", sa.Numeric(5, 4), nullable=True),
        sa.Column("weight_allowance_pct", sa.Numeric(5, 2), nullable=False, server_default="0"),
        sa.Column("treatment_override", sa.String(8), nullable=True),
        sa.Column("not_mine", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        _ts("confirmed_at", nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        *_stamps(),
        sa.ForeignKeyConstraint(["holding_id"], ["holding.id"], ondelete="CASCADE", name=op.f("fk_zakat_card_holding_id_holding")),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE", name=op.f("fk_zakat_card_account_id_account")),
        sa.ForeignKeyConstraint(["lending_id"], ["lending.id"], ondelete="CASCADE", name=op.f("fk_zakat_card_lending_id_lending")),
        sa.CheckConstraint("num_nonnulls(holding_id, account_id, lending_id) = 1", name=op.f("ck_zakat_card_one_target")),
        sa.CheckConstraint("share_pct BETWEEN 0 AND 100", name=op.f("ck_zakat_card_share_range")),
        sa.CheckConstraint("weight_allowance_pct BETWEEN 0 AND 100", name=op.f("ck_zakat_card_allowance_range")),
        sa.CheckConstraint("weight_g IS NULL OR weight_g >= 0", name=op.f("ck_zakat_card_weight_positive")),
        sa.CheckConstraint("purity_fraction IS NULL OR (purity_fraction > 0 AND purity_fraction <= 1)", name=op.f("ck_zakat_card_purity_range")),
        sa.CheckConstraint("metal IS NULL OR metal IN ('gold', 'silver')", name=op.f("ck_zakat_card_metal_known")),
        sa.CheckConstraint("usage IS NULL OR usage IN ('personal', 'investment', 'business', 'resale', 'other')", name=op.f("ck_zakat_card_usage_known")),
        sa.CheckConstraint("form IS NULL OR form IN ('jewellery', 'investment', 'utensil')", name=op.f("ck_zakat_card_form_known")),
        sa.CheckConstraint("treatment_override IS NULL OR treatment_override IN ('include', 'exclude')", name=op.f("ck_zakat_card_override_known")),
    )
    op.create_index("ix_zakat_card_household_id", "zakat_card", ["household_id"])
    for target in ("holding", "account", "lending"):
        op.create_index(f"uq_zakat_card_user_{target}", "zakat_card", ["user_id", f"{target}_id"], unique=True,
                        postgresql_where=sa.text(f"{target}_id IS NOT NULL"))


def _create_audit() -> None:
    op.create_table(
        "zakat_audit",
        *_owner_cols("zakat_audit"),
        sa.Column("entity", sa.String(16), nullable=False),
        _uuid("entity_id", nullable=True),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("before", postgresql.JSONB(), nullable=True),
        sa.Column("after", postgresql.JSONB(), nullable=True),
        _ts("at", nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_zakat_audit_household_user_at", "zakat_audit", ["household_id", "user_id", "at"])


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    have = {c["name"] for c in insp.get_columns("app_user")}
    if "zakat_enabled" not in have:
        op.add_column("app_user", sa.Column("zakat_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    if "zakat_enabled_at" not in have:
        op.add_column("app_user", _ts("zakat_enabled_at", nullable=True))

    if not insp.has_table("zakat_settings"):
        _create_settings()
    if not insp.has_table("zakat_card"):
        _create_card()
    if not insp.has_table("zakat_audit"):
        _create_audit()

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for table in NEW_TABLES:
        for stmt in household_scoped_policy_sql(table):
            op.execute(stmt)
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON zakat_settings, zakat_card, zakat_audit TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON zakat_settings, zakat_card, zakat_audit TO ww_system;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_table("zakat_audit")
    op.drop_table("zakat_card")
    op.drop_table("zakat_settings")
    op.drop_column("app_user", "zakat_enabled_at")
    op.drop_column("app_user", "zakat_enabled")
