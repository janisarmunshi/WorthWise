"""catch-up: bring the chain level with the production schema

Production was built with ``create_all`` plus manual ALTERs, so it is ahead of 0001/0002. This
revision creates, only when absent, everything that exists there but not in the chain:

* tables ``rule``, ``payee``, ``category_budget``, ``instrument``, ``vault``
* enum types ``carryover_mode``, ``rule_stage``
* columns ``account.opening_balance`` and ``transaction.payee_id``
* household RLS policies for the five new tables (SQL generated from ``app.db.rls``)

It is a no-op on production and builds everything on a fresh database. Whatever it actually
created is recorded in ``_ww_migration_created`` so ``downgrade()`` (a separate process) removes
only that.

Revision ID: 0003_catchup
Revises: 0002_add_budget_table
Create Date: 2026-10-17
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0003_catchup"
down_revision = "0002_add_budget_table"
branch_labels = None
depends_on = None

MARKER = "_ww_migration_created"
RLS_TABLES = ["rule", "payee", "category_budget", "instrument", "vault"]

carryover_mode = postgresql.ENUM("rollover", "reset", name="carryover_mode", create_type=False)
rule_stage = postgresql.ENUM("pre", "default", "post", name="rule_stage", create_type=False)


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _ts() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def _record(bind, obj: str) -> None:
    bind.execute(
        sa.text(f"INSERT INTO {MARKER} (revision, object) VALUES (:r, :o)"),
        {"r": revision, "o": obj},
    )


def _enum_exists(bind, name: str) -> bool:
    return bind.execute(sa.text("SELECT 1 FROM pg_type WHERE typname = :n"), {"n": name}).first() is not None


def _policy_exists(bind, table: str) -> bool:
    return (
        bind.execute(
            sa.text("SELECT 1 FROM pg_policies WHERE tablename = :t AND policyname = :p"),
            {"t": table, "p": f"{table}_isolation"},
        ).first()
        is not None
    )


def upgrade() -> None:
    bind = op.get_bind()
    op.execute(f"CREATE TABLE IF NOT EXISTS {MARKER} (revision text NOT NULL, object text NOT NULL)")
    # A re-run starts a clean ledger for this revision.
    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})

    insp = sa.inspect(bind)

    # --- enums
    for name, values in (("carryover_mode", ("rollover", "reset")), ("rule_stage", ("pre", "default", "post"))):
        if not _enum_exists(bind, name):
            postgresql.ENUM(*values, name=name).create(bind, checkfirst=False)
            _record(bind, f"enum:{name}")

    # --- tables (rule before payee: payee.rule_id references rule)
    if not insp.has_table("rule"):
        op.create_table(
            "rule",
            _uuid("household_id", nullable=False),
            sa.Column("stage", rule_stage, nullable=False),
            sa.Column("conditions", postgresql.JSONB(), nullable=False),
            sa.Column("actions", postgresql.JSONB(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            _uuid("id", nullable=False),
            *_ts(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_rule_household_id_household"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_rule")),
        )
        op.create_index(op.f("ix_rule_household_id"), "rule", ["household_id"], unique=False)
        _record(bind, "table:rule")

    if not insp.has_table("payee"):
        op.create_table(
            "payee",
            _uuid("household_id", nullable=False),
            sa.Column("name", sa.String(length=200), nullable=False),
            _uuid("rule_id", nullable=True),
            _uuid("id", nullable=False),
            *_ts(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_payee_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["rule_id"], ["rule.id"], name=op.f("fk_payee_rule_id_rule"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_payee")),
            sa.UniqueConstraint("household_id", "name", name=op.f("uq_payee_household_id")),
        )
        op.create_index(op.f("ix_payee_household_id"), "payee", ["household_id"], unique=False)
        _record(bind, "table:payee")

    if not insp.has_table("category_budget"):
        op.create_table(
            "category_budget",
            _uuid("household_id", nullable=False),
            _uuid("account_id", nullable=False),
            sa.Column("period", sa.String(length=7), nullable=False),
            sa.Column("allocated", sa.Numeric(20, 4), nullable=False),
            sa.Column("carryover_mode", carryover_mode, nullable=False),
            sa.Column("hold_for_next_month", sa.Boolean(), nullable=False),
            _uuid("id", nullable=False),
            *_ts(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_category_budget_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["account_id"], ["account.id"], name=op.f("fk_category_budget_account_id_account"), ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_category_budget")),
            sa.UniqueConstraint("household_id", "account_id", "period", name=op.f("uq_category_budget_household_id")),
        )
        op.create_index(op.f("ix_category_budget_household_id"), "category_budget", ["household_id"], unique=False)
        op.create_index(op.f("ix_category_budget_account_id"), "category_budget", ["account_id"], unique=False)
        _record(bind, "table:category_budget")

    if not insp.has_table("instrument"):
        op.create_table(
            "instrument",
            _uuid("household_id", nullable=False),
            _uuid("project_id", nullable=True),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("kind", sa.String(length=50), nullable=False),
            sa.Column("provider", sa.String(length=200), nullable=True),
            sa.Column("status", sa.String(length=50), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False),
            sa.Column("amount", sa.Numeric(20, 4), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=True),
            sa.Column("end_date", sa.Date(), nullable=True),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            _uuid("id", nullable=False),
            *_ts(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_instrument_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f("fk_instrument_project_id_project"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_instrument")),
        )
        op.create_index(op.f("ix_instrument_household_id"), "instrument", ["household_id"], unique=False)
        op.create_index(op.f("ix_instrument_project_id"), "instrument", ["project_id"], unique=False)
        _record(bind, "table:instrument")

    if not insp.has_table("vault"):
        op.create_table(
            "vault",
            _uuid("household_id", nullable=False),
            _uuid("project_id", nullable=True),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("kind", sa.String(length=50), nullable=False),
            sa.Column("value", sa.Text(), nullable=False),
            sa.Column("details", sa.JSON(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            _uuid("id", nullable=False),
            *_ts(),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_vault_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f("fk_vault_project_id_project"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_vault")),
        )
        op.create_index(op.f("ix_vault_household_id"), "vault", ["household_id"], unique=False)
        op.create_index(op.f("ix_vault_project_id"), "vault", ["project_id"], unique=False)
        _record(bind, "table:vault")

    # --- columns on existing tables
    if "opening_balance" not in {c["name"] for c in insp.get_columns("account")}:
        op.add_column(
            "account",
            sa.Column("opening_balance", sa.Numeric(20, 4), nullable=False, server_default="0"),
        )
        _record(bind, "column:account.opening_balance")

    if "payee_id" not in {c["name"] for c in insp.get_columns("transaction")}:
        op.add_column("transaction", _uuid("payee_id", nullable=True))
        op.create_foreign_key(
            op.f("fk_transaction_payee_id_payee"), "transaction", "payee", ["payee_id"], ["id"], ondelete="SET NULL"
        )
        op.create_index(op.f("ix_transaction_payee_id"), "transaction", ["payee_id"], unique=False)
        _record(bind, "column:transaction.payee_id")

    # --- RLS (idempotent statements; only newly installed policies are recorded for downgrade)
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    for table in RLS_TABLES:
        if _policy_exists(bind, table):
            # Already live (production): leave it untouched so this is a strict no-op there
            # rather than DROP+CREATE-ing a policy that is serving traffic.
            continue
        _record(bind, f"rls:{table}")
        for stmt in household_scoped_policy_sql(table):
            op.execute(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table(MARKER):
        return
    created = {
        r[0]
        for r in bind.execute(sa.text(f"SELECT object FROM {MARKER} WHERE revision = :r"), {"r": revision})
    }

    for table in RLS_TABLES:
        if f"rls:{table}" in created and insp.has_table(table):
            op.execute(f"DROP POLICY IF EXISTS {table}_isolation ON {table};")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;")

    if "column:transaction.payee_id" in created:
        op.drop_index(op.f("ix_transaction_payee_id"), table_name="transaction")
        op.drop_constraint(op.f("fk_transaction_payee_id_payee"), "transaction", type_="foreignkey")
        op.drop_column("transaction", "payee_id")
    if "column:account.opening_balance" in created:
        op.drop_column("account", "opening_balance")

    # payee before rule (payee.rule_id -> rule)
    for table in ("vault", "instrument", "category_budget", "payee", "rule"):
        if f"table:{table}" in created:
            op.drop_table(table)

    for name in ("carryover_mode", "rule_stage"):
        if f"enum:{name}" in created:
            op.execute(f"DROP TYPE IF EXISTS {name}")

    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    if bind.execute(sa.text(f"SELECT count(*) FROM {MARKER}")).scalar_one() == 0:
        op.drop_table(MARKER)
