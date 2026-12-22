"""To-dos: folders with Only me or project visibility, a default folder per person, quick add, assigning.

Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.integration.helpers import TEST_DB_URL

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def test_todo_tables_have_row_security(env):
    _, sys_sessions, _ = env
    async with sys_sessions() as s:
        rows = (await s.execute(text(
            "SELECT tablename FROM pg_policies WHERE tablename IN ('todo_folder','todo','todo_pref')"))).scalars().all()
    assert sorted(rows) == ["todo", "todo_folder", "todo_pref"]
