"""Migration 0035 drops the envelope budget table, but never while it still holds allocations."""

import importlib.util
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

TEST_DB_URL = os.getenv("WW_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0035_drop_envelope.py"


def _guard():
    spec = importlib.util.spec_from_file_location("m0035", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.guard


@pytest.fixture
def conn():
    eng = create_engine(TEST_DB_URL.replace("+asyncpg", "+psycopg"))
    with eng.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()
    eng.dispose()


def test_drop_refuses_when_rows_exist(conn):
    guard = _guard()
    conn.execute(text("CREATE TEMP TABLE category_budget (id int)"))
    guard(conn)  # empty: fine
    conn.execute(text("INSERT INTO category_budget VALUES (1)"))
    with pytest.raises(RuntimeError, match="category_budget has rows; export them before dropping"):
        guard(conn)


def test_guard_passes_when_the_table_is_already_gone(conn):
    _guard()(conn)


def test_guard_sees_rows_hidden_by_row_level_security(conn):
    """Production runs migrations as the table's non-superuser owner under FORCE RLS, with no household set."""
    role = "ww_guard_owner"
    conn.execute(text(f"CREATE ROLE {role} NOLOGIN NOSUPERUSER NOBYPASSRLS"))
    conn.execute(text(f"CREATE SCHEMA ww_guard_test AUTHORIZATION {role}"))
    conn.execute(text("SET LOCAL search_path = ww_guard_test"))
    conn.execute(text("CREATE TABLE category_budget (id int, household_id uuid)"))
    conn.execute(text("INSERT INTO category_budget VALUES (1, gen_random_uuid())"))
    conn.execute(text(f"ALTER TABLE category_budget OWNER TO {role}"))
    conn.execute(text("ALTER TABLE category_budget ENABLE ROW LEVEL SECURITY"))
    conn.execute(text("ALTER TABLE category_budget FORCE ROW LEVEL SECURITY"))
    conn.execute(text(
        "CREATE POLICY category_budget_isolation ON category_budget "
        "USING (household_id::text = current_setting('app.current_household', true))"))
    conn.execute(text(f"SET LOCAL ROLE {role}"))
    assert conn.execute(text("SELECT count(*) FROM category_budget")).scalar() == 0  # what the old guard saw
    with pytest.raises(RuntimeError, match="category_budget has rows"):
        _guard()(conn)
