"""central IAM: household.auth_org_id, audit_log, token_revocation

* ``household.auth_org_id`` (UUID, NOT NULL, UNIQUE): existing rows are backfilled with
  ``gen_random_uuid()`` placeholders, later replaced with real authYantra org ids.
* ``audit_log`` (household RLS policy, nullable household predicate)
* ``token_revocation`` (no household_id, no RLS)
* ``ww_app`` grants on the two new tables, when that role exists

Every step is guarded so a database that already has the objects (production, built via
``create_all``) is left untouched; created objects are recorded in ``_ww_migration_created`` so
``downgrade()`` removes only those.

Revision ID: 0004_central_iam
Revises: 0003_catchup
Create Date: 2026-10-17
"""
# ruff: noqa: E501

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql

revision = "0004_central_iam"
down_revision = "0003_catchup"
branch_labels = None
depends_on = None

MARKER = "_ww_migration_created"
UQ_NAME = "uq_household_auth_org_id"


def _uuid(name: str, **kw) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **kw)


def _record(bind, obj: str) -> None:
    bind.execute(sa.text(f"INSERT INTO {MARKER} (revision, object) VALUES (:r, :o)"), {"r": revision, "o": obj})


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

    # --- household.auth_org_id
    hh_cols = {c["name"]: c for c in insp.get_columns("household")}
    if "auth_org_id" not in hh_cols:
        op.add_column("household", _uuid("auth_org_id", nullable=True))
        _record(bind, "column:household.auth_org_id")
        hh_cols = {c["name"]: c for c in sa.inspect(bind).get_columns("household")}
    # Production runs this as the non-superuser table owner and household has FORCE ROW LEVEL
    # SECURITY, so without lifting FORCE the UPDATE sees no rows (no RLS GUCs are set) and the
    # NOT NULL step fails. Lift it for this one statement; DDL is transactional, so FORCE is
    # never off outside this migration's transaction.
    forced = bool(
        bind.execute(sa.text("SELECT relforcerowsecurity FROM pg_class WHERE oid = 'household'::regclass")).scalar()
    )
    if forced:
        op.execute("ALTER TABLE household NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE household SET auth_org_id = gen_random_uuid() WHERE auth_org_id IS NULL")
    if forced:
        op.execute("ALTER TABLE household FORCE ROW LEVEL SECURITY")
    if hh_cols["auth_org_id"]["nullable"]:
        op.alter_column("household", "auth_org_id", nullable=False)
    if not any(
        u["column_names"] == ["auth_org_id"] for u in sa.inspect(bind).get_unique_constraints("household")
    ):
        op.create_unique_constraint(op.f(UQ_NAME), "household", ["auth_org_id"])
        _record(bind, f"unique:{UQ_NAME}")

    # --- audit_log
    if not insp.has_table("audit_log"):
        op.create_table(
            "audit_log",
            _uuid("id", nullable=False),
            _uuid("household_id", nullable=True),
            sa.Column("actor_sub", sa.String(length=255), nullable=False),
            sa.Column("action", sa.String(length=64), nullable=False),
            sa.Column("method", sa.String(length=10), nullable=False),
            sa.Column("path", sa.String(length=500), nullable=False),
            _uuid("target_org_id", nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["household_id"], ["household.id"], name=op.f("fk_audit_log_household_id_household"), ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
        )
        op.create_index("ix_audit_log_household_id_created_at", "audit_log", ["household_id", "created_at"], unique=False)
        _record(bind, "table:audit_log")

    # --- token_revocation
    if not insp.has_table("token_revocation"):
        op.create_table(
            "token_revocation",
            sa.Column("sub", sa.String(length=255), nullable=False),
            _uuid("org_id", nullable=False),
            sa.Column("not_before", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("sub", "org_id", name=op.f("pk_token_revocation")),
        )
        _record(bind, "table:token_revocation")

    # --- RLS for audit_log (token_revocation intentionally has none)
    for stmt in GUC_FUNCTIONS:
        op.execute(stmt)
    if not _policy_exists(bind, "audit_log"):
        _record(bind, "rls:audit_log")
        for stmt in household_scoped_policy_sql("audit_log"):
            op.execute(stmt)

    # --- grants
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON audit_log, token_revocation TO ww_app;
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
    created = {
        r[0] for r in bind.execute(sa.text(f"SELECT object FROM {MARKER} WHERE revision = :r"), {"r": revision})
    }

    if "rls:audit_log" in created and insp.has_table("audit_log"):
        op.execute("DROP POLICY IF EXISTS audit_log_isolation ON audit_log;")
        op.execute("ALTER TABLE audit_log NO FORCE ROW LEVEL SECURITY;")
        op.execute("ALTER TABLE audit_log DISABLE ROW LEVEL SECURITY;")
    if "table:token_revocation" in created:
        op.drop_table("token_revocation")
    if "table:audit_log" in created:
        op.drop_index("ix_audit_log_household_id_created_at", table_name="audit_log")
        op.drop_table("audit_log")
    if f"unique:{UQ_NAME}" in created:
        op.drop_constraint(op.f(UQ_NAME), "household", type_="unique")
    if "column:household.auth_org_id" in created:
        op.drop_column("household", "auth_org_id")

    bind.execute(sa.text(f"DELETE FROM {MARKER} WHERE revision = :r"), {"r": revision})
    if bind.execute(sa.text(f"SELECT count(*) FROM {MARKER}")).scalar_one() == 0:
        op.drop_table(MARKER)
