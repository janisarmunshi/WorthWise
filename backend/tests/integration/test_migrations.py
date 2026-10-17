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
