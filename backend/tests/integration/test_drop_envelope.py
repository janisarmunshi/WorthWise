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
