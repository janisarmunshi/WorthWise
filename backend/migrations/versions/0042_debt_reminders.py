"""reminders to people who owe you: one setup per receivable account; loan contacts move onto it

* ``debtor``: the reminder setup of one receivable account (unique per account), with the contact details,
  stops and link version that loans kept on themselves until now.
* ``debt_reminder_settings``: the organisation's levels and wording (one row per organisation; none means
  the defaults).
* Every loan with a contact (email or phone) or with automatic reminders gets a setup on its account,
  switched on for automatic loans, which then keep ``reminder_mode = 'manual'`` (``auto`` lives on the
  setup now). An automatic loan whose six weekly overdue reminders all went out for its due date, or that is
  already past the old schedule (49 days or more after its due date, when the old sender had no stage left),
  moves over as ended for that date, already noted (no morning note for an ending from before the upgrade),
  so a borrower the old sender had gone quiet on is not woken up.
* ``lending`` loses ``contact_phone``, ``contact_email``, ``stops``, ``borrower_link_version`` and
  ``whatsapp_consent_at``. Downgrade copies them back from the setups (and ``auto`` where switched on).

Both new tables are household-scoped with forced RLS; ``ww_app`` reads and writes them, ``ww_system`` may
only SELECT. The tables the copy reads or writes force row-level security and the migration role is not a
superuser, so forcing is lifted for the copy and put back in the same transaction (as in 0040).

Revision ID: 0042_debt_reminders
Revises: 0041_subscription_alerts
Create Date: 2026-12-28
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0042_debt_reminders"
down_revision = "0041_subscription_alerts"
branch_labels = None
depends_on = None

NEW_TABLES = ("debtor", "debt_reminder_settings")
COPY_TABLES = ("debtor", "lending", "notification")
LOAN_COLUMNS = ("contact_phone", "contact_email", "stops", "borrower_link_version", "whatsapp_consent_at")


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _unforced(tables: tuple[str, ...], statements: list[str]) -> None:
    for t in tables:
        op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
    for stmt in statements:
        op.execute(stmt)
    for t in tables:
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")


def _create_debtor() -> None:
    op.create_table(
        "debtor",
        _uuid("id", nullable=False),
        _uuid("household_id", nullable=False),
        _uuid("account_id", nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("whatsapp_consent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stops", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("link_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("term_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("owed_since", sa.Date(), nullable=True),
        sa.Column("hold_level", sa.SmallInteger(), nullable=True),
        sa.Column("raised_level", sa.SmallInteger(), nullable=True),
        sa.Column("paused_until", sa.Date(), nullable=True),
        sa.Column("ended_for", sa.Date(), nullable=True),
        sa.Column("ended_noted", sa.Boolean(), nullable=False, server_default=sa.false()),
        _uuid("set_up_by", nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_debtor_household_id_household"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_debtor_account_id_account"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["set_up_by"], ["app_user.id"], name=op.f("fk_debtor_set_up_by_app_user"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_debtor")),
        sa.UniqueConstraint("account_id", name=op.f("uq_debtor_account_id")),
    )


def _create_settings() -> None:
    op.create_table(
        "debt_reminder_settings",
        _uuid("household_id", nullable=False),
        sa.Column("levels", postgresql.JSONB(), nullable=True),
        sa.Column("heads_up", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_debt_reminder_settings_household_id_household"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("household_id", name=op.f("pk_debt_reminder_settings")),
    )


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("debtor"):
        _create_debtor()
    op.execute("CREATE INDEX IF NOT EXISTS ix_debtor_household_id ON debtor (household_id)")
    if not insp.has_table("debt_reminder_settings"):
        _create_settings()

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
                GRANT SELECT, INSERT, UPDATE, DELETE ON debtor, debt_reminder_settings TO ww_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system') THEN
                GRANT SELECT ON debtor, debt_reminder_settings TO ww_system;
            END IF;
        END
        $$;
        """
    )

    have = {c["name"] for c in insp.get_columns("lending")}
    if set(LOAN_COLUMNS) <= have:
        _move_loan_contacts()
    for col in LOAN_COLUMNS:
        if col in have:
            op.drop_column("lending", col)


def _move_loan_contacts() -> None:
    # one setup per account: should two loans ever share an account, the automatic one, else the newest, wins
    _unforced(COPY_TABLES, [
        """
        INSERT INTO debtor (id, household_id, account_id, name, email, phone, whatsapp_consent_at, stops, link_version,
                            enabled, ended_for, ended_noted, set_up_by)
        SELECT DISTINCT ON (l.account_id)
               gen_random_uuid(), l.household_id, l.account_id, l.person, l.contact_email, l.contact_phone,
               l.whatsapp_consent_at, l.stops, l.borrower_link_version, l.reminder_mode = 'auto',
               f.due_on, f.due_on IS NOT NULL, l.created_by
        FROM lending l
        LEFT JOIN LATERAL (
            SELECT l.due_on
            WHERE l.reminder_mode = 'auto' AND l.due_on IS NOT NULL
              AND ((SELECT count(DISTINCT n.stage_number) FROM notification n
                    WHERE n.kind = 'lending_reminder' AND n.subject_id = l.id AND n.stage = 'overdue'
                      AND n.for_date = l.due_on AND n.stage_number BETWEEN 1 AND 6
                      AND n.status IN ('sent', 'sending')) = 6
                   -- past the old schedule: lending_reminders.current_stage has no stage left once
                   -- (today - due_on) // 7 > 6, i.e. 49 days or more after the due date
                   OR current_date - l.due_on >= 49)
        ) f ON true
        -- a loan whose email was cleared keeps its stops: adding the address back must not wake it up
        WHERE l.contact_email IS NOT NULL OR l.contact_phone IS NOT NULL OR l.reminder_mode = 'auto'
           OR l.stops <> '{}'::jsonb
        ORDER BY l.account_id, l.reminder_mode = 'auto' DESC, l.created_at DESC
        ON CONFLICT (account_id) DO NOTHING
        """,
        "UPDATE lending SET reminder_mode = 'manual' WHERE reminder_mode = 'auto'",
    ])


def downgrade() -> None:
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("lending")}
    for col in (
        sa.Column("contact_phone", sa.String(20), nullable=True),
        sa.Column("contact_email", sa.String(320), nullable=True),
        sa.Column("stops", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("borrower_link_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("whatsapp_consent_at", sa.DateTime(timezone=True), nullable=True),
    ):
        if col.name not in have:
            op.add_column("lending", col)
    _unforced(("debtor", "lending"), [
        """
        UPDATE lending l
           SET contact_email = d.email, contact_phone = d.phone, whatsapp_consent_at = d.whatsapp_consent_at,
               stops = d.stops, borrower_link_version = d.link_version,
               reminder_mode = CASE WHEN d.enabled THEN 'auto' ELSE l.reminder_mode END
          FROM debtor d
         WHERE d.account_id = l.account_id
        """,
    ])
    op.drop_table("debt_reminder_settings")
    op.drop_table("debtor")
