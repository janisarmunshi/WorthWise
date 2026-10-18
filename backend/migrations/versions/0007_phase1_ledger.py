"""phase 1 ledger: void/correct/reverse links, audit details, lock date, templates

* ``transaction``: notes, replaces_id, reversal_of_id, voided_at/by, void_reason, is_opening,
  attachment_name/type
* ``audit_log``: details (JSONB), transaction_id (indexed, no FK)
* ``household.lock_date``
* ``transaction_template`` (household RLS policy) + ``ww_app`` grants when that role exists

Every step is guarded (a database built via ``create_all`` may already have the objects) and
created objects are recorded in ``_ww_migration_created`` so ``downgrade()`` removes only those.
No data is updated, so FORCE ROW LEVEL SECURITY never needs lifting.

Revision ID: 0007_phase1_ledger
Revises: 0006_household_is_active
Create Date: 2026-10-18
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0007_phase1_ledger"
down_revision = "0006_household_is_active"
branch_labels = None
depends_on = None

MARKER = "_ww_migration_created"
TEMPLATE = "transaction_template"
AUDIT_IX = "ix_audit_log_transaction_id"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _columns() -> dict[str, list[sa.Column]]:
    return {
        "transaction": [
            sa.Column("notes", sa.Text(), nullable=True),
            _uuid("replaces_id", nullable=True),
            _uuid("reversal_of_id", nullable=True),
            sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
            _uuid("voided_by", nullable=True),
            sa.Column("void_reason", sa.String(length=200), nullable=True),
            sa.Column("is_opening", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("attachment_name", sa.String(length=255), nullable=True),
            sa.Column("attachment_type", sa.String(length=100), nullable=True),
        ],
        "audit_log": [
            sa.Column("details", postgresql.JSONB(), nullable=True),
            _uuid("transaction_id", nullable=True),
        ],
        "household": [sa.Column("lock_date", sa.Date(), nullable=True)],
    }


# (constraint name, local column, referred table, ondelete)
_FKS = [
    ("fk_transaction_replaces_id_transaction", "replaces_id", "transaction", "SET NULL"),
    ("fk_transaction_reversal_of_id_transaction", "reversal_of_id", "transaction", "SET NULL"),
    ("fk_transaction_voided_by_app_user", "voided_by", "app_user", "SET NULL"),
]


def _record(bind, obj: str) -> None:
    bind.execute(sa.text(f"INSERT INTO {MARKER} (revision, object) VALUES (:r, :o)"), {"r": revision, "o": obj})


def _recorded(bind) -> set[str]:
    return {r[0] for r in bind.execute(sa.text(f"SELECT object FROM {MARKER} WHERE revision = :r"), {"r": revision})}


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
    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    insp = sa.inspect(bind)

    for table, cols in _columns().items():
        existing = {c["name"] for c in insp.get_columns(table)}
        for col in cols:
            if col.name not in existing:
                op.add_column(table, col)
                _record(bind, f"column:{table}.{col.name}")

    # Foreign keys are only added for columns this revision created; a pre-existing column
    # (production built via create_all) already carries whatever constraint it was built with.
    created = _recorded(bind)
    for name, col, ref, ondelete in _FKS:
        if f"column:transaction.{col}" in created:
            op.create_foreign_key(name, "transaction", ref, [col], ["id"], ondelete=ondelete)

    insp = sa.inspect(bind)
    if AUDIT_IX not in {i["name"] for i in insp.get_indexes("audit_log")}:
        op.create_index(AUDIT_IX, "audit_log", ["transaction_id"], unique=False)
        _record(bind, f"index:{AUDIT_IX}")

    if not insp.has_table(TEMPLATE):
        op.create_table(
            TEMPLATE,
            _uuid("id", nullable=False),
            _uuid("household_id", nullable=False),
            _uuid("project_id", nullable=True),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            _uuid("payee_id", nullable=True),
            sa.Column("lines", postgresql.JSONB(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_transaction_template_household_id_household"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["project.id"], name=op.f("fk_transaction_template_project_id_project"), ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["payee_id"], ["payee.id"], name=op.f("fk_transaction_template_payee_id_payee"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction_template")),
        )
        op.create_index(op.f("ix_transaction_template_household_id"), TEMPLATE, ["household_id"], unique=False)
        op.create_index(op.f("ix_transaction_template_project_id"), TEMPLATE, ["project_id"], unique=False)
        _record(bind, f"table:{TEMPLATE}")

    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    if not _policy_exists(bind, TEMPLATE):
        _record(bind, f"rls:{TEMPLATE}")
        for stmt in household_scoped_policy_sql(TEMPLATE):
            op.execute(stmt)

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {TEMPLATE} TO ww_app;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not insp.has_table(MARKER):
        return
    created = _recorded(bind)

    if f"table:{TEMPLATE}" in created and insp.has_table(TEMPLATE):
        op.execute(f"DROP POLICY IF EXISTS {TEMPLATE}_isolation ON {TEMPLATE};")
        op.drop_table(TEMPLATE)  # also drops its indexes and RLS state
    if f"index:{AUDIT_IX}" in created:
        op.drop_index(AUDIT_IX, table_name="audit_log")
    for name, col, _ref, _od in _FKS:
        if f"column:transaction.{col}" in created:
            op.drop_constraint(name, "transaction", type_="foreignkey")
    for table, cols in _columns().items():
        for col in reversed(cols):
            if f"column:{table}.{col.name}" in created:
                op.drop_column(table, col.name)

    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    if bind.execute(sa.text(f"SELECT count(*) FROM {MARKER}")).scalar_one() == 0:
        op.drop_table(MARKER)
