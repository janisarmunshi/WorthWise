"""Alembic chain tests against throwaway databases (gated on WW_TEST_DATABASE_URL).

Each test creates its own ``ww_mig_<uuid>`` database; the shared ``worthwise`` DB is untouched.
"""

from __future__ import annotations

import os
import uuid

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

import app.models  # noqa: F401
from app.db.rls import GUC_FUNCTIONS, household_scoped_policy_sql
from app.core.config import settings
from app.db.base import Base

TEST_DB_URL = os.getenv("WW_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

NEW_TABLES = ["category_budget", "payee", "rule", "instrument", "vault"]
RLS_TABLES = ["category_budget", "payee", "rule", "instrument", "vault"]
ENUMS = ["carryover_mode", "rule_stage"]
PROD_RLS = ["category_budget", "payee", "rule"]
REV_0002 = "0002_add_budget_table"


def _cfg() -> Config:
    return Config("alembic.ini")


def _head() -> str:
    return ScriptDirectory.from_config(_cfg()).get_current_head()


@pytest.fixture
def db_url(monkeypatch):
    base = make_url(TEST_DB_URL).set(drivername="postgresql+psycopg")
    name = f"ww_mig_{uuid.uuid4().hex[:12]}"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setattr(settings, "database_url_sync", url)
    try:
        yield url
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def _version(eng) -> str:
    with eng.connect() as c:
        return c.execute(text("select version_num from alembic_version")).scalar_one()


def _policies(eng) -> dict[str, int]:
    with eng.connect() as c:
        rows = c.execute(text("select tablename, count(*) from pg_policies group by 1")).all()
    return {t: n for t, n in rows}


def _enums(eng) -> set[str]:
    with eng.connect() as c:
        return {r[0] for r in c.execute(text("select typname from pg_type where typtype='e'"))}


def _assert_full_schema(eng) -> None:
    insp = inspect(eng)
    for t in NEW_TABLES:
        assert insp.has_table(t), t
    assert {"carryover_mode", "rule_stage"} <= _enums(eng)
    cols = {c["name"]: c for c in insp.get_columns("account")}
    assert not cols["opening_balance"]["nullable"]
    pcol = {c["name"]: c for c in insp.get_columns("transaction")}["payee_id"]
    assert pcol["nullable"]
    pol = _policies(eng)
    for t in RLS_TABLES:
        assert pol.get(t) == 1, (t, pol)


def test_fresh_upgrade_head(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        _assert_full_schema(eng)
        assert _version(eng) == _head()
        # downgrade removes what 0003 created
        command.downgrade(cfg, REV_0002)
        insp = inspect(eng)
        for t in NEW_TABLES:
            assert not insp.has_table(t), t
        assert not {"carryover_mode", "rule_stage"} & _enums(eng)
        assert "opening_balance" not in {c["name"] for c in insp.get_columns("account")}
        assert "payee_id" not in {c["name"] for c in insp.get_columns("transaction")}
        assert insp.has_table("budget")
        # re-upgrade works
        command.upgrade(cfg, "head")
        _assert_full_schema(eng)
    finally:
        eng.dispose()


def test_upgrade_on_ahead_of_chain_db(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0002)
    eng = create_engine(db_url)
    try:
        Base.metadata.create_all(eng)  # production-like: schema ahead of the chain
        # ...and the two columns on pre-existing tables were added by manual ALTERs
        with eng.begin() as c:
            c.execute(text("ALTER TABLE account ADD COLUMN opening_balance numeric(20,4) NOT NULL DEFAULT 0"))
            c.execute(text("ALTER TABLE transaction ADD COLUMN payee_id uuid REFERENCES payee(id) ON DELETE SET NULL"))
        # production already has RLS on these three (installed manually); instrument/vault none
        with eng.begin() as c:
            for stmt in GUC_FUNCTIONS:
                c.execute(text(stmt))
            for t in PROD_RLS:
                for stmt in household_scoped_policy_sql(t):
                    c.execute(text(stmt))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        _assert_full_schema(eng)
        # downgrade must not remove pre-existing objects, including production's policies
        command.downgrade(cfg, REV_0002)
        pol = _policies(eng)
        for t in PROD_RLS:
            assert pol.get(t) == 1, (t, pol)
        for t in ("instrument", "vault"):
            assert t not in pol, (t, pol)
        insp = inspect(eng)
        for t in NEW_TABLES:
            assert insp.has_table(t), t
        assert {"carryover_mode", "rule_stage"} <= _enums(eng)
        assert "opening_balance" in {c["name"] for c in insp.get_columns("account")}
        assert "payee_id" in {c["name"] for c in insp.get_columns("transaction")}
    finally:
        eng.dispose()


REV_0003 = "0003_catchup"


def _assert_central_iam(eng) -> None:
    insp = inspect(eng)
    col = {c["name"]: c for c in insp.get_columns("household")}["auth_org_id"]
    assert not col["nullable"]
    uniques = [u["column_names"] for u in insp.get_unique_constraints("household")]
    assert ["auth_org_id"] in uniques
    assert insp.has_table("audit_log")
    assert insp.has_table("token_revocation")
    pol = _policies(eng)
    assert pol.get("audit_log") == 1, pol
    assert "token_revocation" not in pol, pol
    assert {c["name"] for c in insp.get_columns("audit_log")} >= {
        "id", "household_id", "actor_sub", "action", "method", "path", "target_org_id", "created_at",
    }
    assert insp.get_pk_constraint("token_revocation")["constrained_columns"] == ["sub", "org_id"]


def test_central_iam_schema_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        assert _version(eng) == _head()
        _assert_central_iam(eng)
        command.downgrade(cfg, REV_0003)
        assert _version(eng) == REV_0003
        insp = inspect(eng)
        assert not insp.has_table("audit_log")
        assert not insp.has_table("token_revocation")
        assert "auth_org_id" not in {c["name"] for c in insp.get_columns("household")}
        command.upgrade(cfg, "head")
        _assert_central_iam(eng)
    finally:
        eng.dispose()


def test_existing_household_gets_placeholder_auth_org_id(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0003)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            uid, h1, h2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
                {"i": uid, "s": "sub-1"},
            )
            for h, n in ((h1, "A"), (h2, "B")):
                c.execute(
                    text("INSERT INTO household (id, name, owner_user_id, base_currency) VALUES (:i, :n, :o, 'USD')"),
                    {"i": h, "n": n, "o": uid},
                )
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            vals = c.execute(text("SELECT auth_org_id FROM household")).scalars().all()
        assert len(vals) == 2 and None not in vals and len(set(vals)) == 2
        _assert_central_iam(eng)
    finally:
        eng.dispose()


def test_placeholder_backfill_as_non_superuser_owner_under_forced_rls(db_url):
    """Production: migrations run as the non-superuser schema owner and household has FORCE RLS.

    The placeholder UPDATE must still reach every row (it used to match none, so the NOT NULL
    step failed), and FORCE RLS must be back in place afterwards.
    """
    from app.db.rls import SPECIAL_POLICIES

    cfg = _cfg()
    command.upgrade(cfg, REV_0003)
    owner = f"ww_mig_owner_{uuid.uuid4().hex[:8]}"
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:
            for stmt in GUC_FUNCTIONS:
                c.execute(text(stmt))
            for stmt in SPECIAL_POLICIES:
                c.execute(text(stmt))
            uid, h1 = uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
                {"i": uid, "s": "sub-rls"},
            )
            c.execute(
                text("INSERT INTO household (id, name, owner_user_id, base_currency) VALUES (:i, 'A', :o, 'USD')"),
                {"i": h1, "o": uid},
            )
            # hand everything to a non-superuser owner, like the production `worthwise` role
            c.execute(text(f"CREATE ROLE {owner} LOGIN PASSWORD 'pw' NOSUPERUSER NOBYPASSRLS"))
            c.execute(text(f"ALTER SCHEMA public OWNER TO {owner}"))
            c.execute(text(f"""
                DO $$ DECLARE r record; BEGIN
                  FOR r IN SELECT c.relname, c.relkind FROM pg_class c
                           WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r','S','v') LOOP
                    EXECUTE format('ALTER %s %I OWNER TO {owner}',
                                   CASE r.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW' ELSE 'TABLE' END, r.relname);
                  END LOOP;
                  FOR r IN SELECT t.typname FROM pg_type t
                           WHERE t.typnamespace = 'public'::regnamespace AND t.typtype = 'e' LOOP
                    EXECUTE format('ALTER TYPE %I OWNER TO {owner}', r.typname);
                  END LOOP;
                  FOR r IN SELECT p.oid::regprocedure AS sig FROM pg_proc p
                           WHERE p.pronamespace = 'public'::regnamespace LOOP
                    EXECUTE format('ALTER FUNCTION %s OWNER TO {owner}', r.sig);
                  END LOOP;
                END $$;
            """))
        owner_url = make_url(db_url).set(username=owner, password="pw").render_as_string(hide_password=False)
        settings.database_url_sync = owner_url  # db_url fixture's monkeypatch restores it
        command.upgrade(cfg, "head")
        with eng.connect() as c:
            vals = c.execute(text("SELECT auth_org_id FROM household")).scalars().all()
            forced = c.execute(text("SELECT relforcerowsecurity FROM pg_class WHERE relname = 'household'")).scalar_one()
        assert len(vals) == 1 and None not in vals
        assert forced is True
        assert _version(eng) == _head()
    finally:
        eng.dispose()
        admin = create_engine(make_url(TEST_DB_URL).set(drivername="postgresql+psycopg"), isolation_level="AUTOCOMMIT")
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{make_url(db_url).database}" WITH (FORCE)'))
            c.execute(text(f"DROP ROLE IF EXISTS {owner}"))
        admin.dispose()


def test_upgrade_ahead_of_chain_keeps_central_iam_on_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0002)
    eng = create_engine(db_url)
    try:
        Base.metadata.create_all(eng)  # creates audit_log/token_revocation (household pre-exists)
        with eng.begin() as c:  # production's manual ALTER
            c.execute(text("ALTER TABLE household ADD COLUMN auth_org_id uuid NOT NULL DEFAULT gen_random_uuid()"))
            c.execute(text("ALTER TABLE household ALTER COLUMN auth_org_id DROP DEFAULT"))
            c.execute(text("ALTER TABLE household ADD CONSTRAINT uq_household_auth_org_id UNIQUE (auth_org_id)"))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        command.downgrade(cfg, REV_0003)
        insp = inspect(eng)
        assert insp.has_table("audit_log") and insp.has_table("token_revocation")
        assert "auth_org_id" in {c["name"] for c in insp.get_columns("household")}
    finally:
        eng.dispose()


REV_0004 = "0004_central_iam"


def _member_cols(eng) -> set[str]:
    return {c["name"] for c in inspect(eng).get_columns("household_member")}


def test_member_org_role_column_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        assert "org_role" in _member_cols(eng)
        command.downgrade(cfg, REV_0004)
        assert "org_role" not in _member_cols(eng)
        command.upgrade(cfg, "head")
        assert "org_role" in _member_cols(eng)
    finally:
        eng.dispose()


def test_member_org_role_preexisting_is_kept_on_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0002)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # production's manual ALTER, ahead of the chain
            c.execute(text("ALTER TABLE household_member ADD COLUMN org_role varchar(32)"))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        command.downgrade(cfg, REV_0004)
        assert "org_role" in _member_cols(eng)
    finally:
        eng.dispose()


REV_0005 = "0005_member_org_role"


def _household_active_col(eng):
    return {c["name"]: c for c in inspect(eng).get_columns("household")}.get("is_active")


def test_household_is_active_column_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0005)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # a pre-existing household gets the default
            uid, hid = uuid.uuid4(), uuid.uuid4()
            c.execute(
                text("INSERT INTO app_user (id, auth_subject, email_verified, enter_as_tab) VALUES (:i, :s, false, true)"),
                {"i": uid, "s": "sub-a"},
            )
            c.execute(
                text("INSERT INTO household (id, name, owner_user_id, base_currency, auth_org_id) VALUES (:i, :n, :o, :c, gen_random_uuid())"),
                {"i": hid, "n": "H", "o": uid, "c": "USD"},
            )
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        col = _household_active_col(eng)
        assert col is not None and not col["nullable"]
        assert str(col["type"]).upper() == "BOOLEAN"
        assert "true" in str(col["default"]).lower()
        with eng.connect() as c:
            assert c.execute(text("SELECT is_active FROM household")).scalar_one() is True
        command.downgrade(cfg, REV_0005)
        assert _household_active_col(eng) is None
        command.upgrade(cfg, "head")
        assert _household_active_col(eng) is not None
    finally:
        eng.dispose()


def test_household_is_active_preexisting_is_kept_on_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, REV_0005)
    eng = create_engine(db_url)
    try:
        with eng.begin() as c:  # production's manual ALTER, ahead of the chain
            c.execute(text("ALTER TABLE household ADD COLUMN is_active boolean NOT NULL DEFAULT true"))
        command.upgrade(cfg, "head")
        assert _version(eng) == _head()
        command.downgrade(cfg, REV_0005)
        assert _household_active_col(eng) is not None
    finally:
        eng.dispose()


REV_0006 = "0006_household_is_active"


def test_phase1_schema_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        tcols = {c["name"] for c in insp.get_columns("transaction")}
        assert {"notes", "replaces_id", "reversal_of_id", "voided_at", "voided_by",
                "void_reason", "is_opening", "attachment_name", "attachment_type"} <= tcols
        assert {"details", "transaction_id"} <= {c["name"] for c in insp.get_columns("audit_log")}
        assert "lock_date" in {c["name"] for c in insp.get_columns("household")}
        assert insp.has_table("transaction_template")
        assert _policies(eng).get("transaction_template") == 1
        command.downgrade(cfg, REV_0006)
        insp = inspect(eng)
        assert not insp.has_table("transaction_template")
        assert "notes" not in {c["name"] for c in insp.get_columns("transaction")}
        command.upgrade(cfg, "head")
    finally:
        eng.dispose()
