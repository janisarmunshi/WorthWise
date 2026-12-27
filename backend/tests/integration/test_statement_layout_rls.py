"""Statement layouts: an organisation sees its own and shared layouts, and writes only its own."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.core.db import set_rls_context
from app.models.account import Account
from app.models.statement_layout import StatementLayout
from tests.integration.helpers import TEST_DB_URL, book, make_org

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")

ANCHORS = {"total_due": {"label": "total amount due", "where": "same_line", "index": 0}}


async def _household_id(sys_sessions, project_id: str):
    async with sys_sessions() as s:
        return (await s.execute(text("SELECT household_id FROM project WHERE id = :p"), {"p": project_id})).scalar_one()


def _layout(household_id, status="private", name="Bank card"):
    return StatementLayout(id=uuid.uuid4(), household_id=household_id, name=name, bank="", anchors=ANCHORS, status=status)


async def _two_orgs(client, sys_sessions):
    a = await book(client, (await make_org(client))[0])
    b = await book(client, (await make_org(client))[0])
    return a, await _household_id(sys_sessions, a["project"]), await _household_id(sys_sessions, b["project"])


async def test_an_organisation_sees_its_own_and_shared_layouts_only(env):
    client, sys_sessions, app_sessions = env
    _, hh_a, hh_b = await _two_orgs(client, sys_sessions)
    async with sys_sessions() as s:
        s.add_all([_layout(hh_a, name="a private"), _layout(hh_a, "offered", "a offered"), _layout(hh_b, name="b private"),
                   _layout(None, "shared", "everyone"), _layout(None, "withdrawn", "gone")])
        await s.commit()
    async with app_sessions() as s:
        async with s.begin():
            await set_rls_context(s, household_id=str(hh_a), user_id=None)
            names = sorted((await s.execute(select(StatementLayout.name))).scalars())
            assert names == ["a offered", "a private", "everyone"]
        async with s.begin():
            await set_rls_context(s, household_id=str(hh_b), user_id=None)
            assert sorted((await s.execute(select(StatementLayout.name))).scalars()) == ["b private", "everyone"]


async def test_an_organisation_cannot_write_a_shared_row(env):
    client, sys_sessions, app_sessions = env
    _, hh_a, _ = await _two_orgs(client, sys_sessions)
    shared = _layout(None, "shared", "everyone")
    async with sys_sessions() as s:
        s.add(shared)
        await s.commit()
    async with app_sessions() as s:
        async with s.begin():
            await set_rls_context(s, household_id=str(hh_a), user_id=None)
            result = await s.execute(update(StatementLayout).where(StatementLayout.id == shared.id).values(name="mine now"))
            assert result.rowcount == 0
        with pytest.raises(DBAPIError):
            async with s.begin():
                await set_rls_context(s, household_id=str(hh_a), user_id=None)
                s.add(_layout(None, "shared", "sneaked in"))
                await s.flush()


async def test_deleting_a_layout_clears_cards(env):
    client, sys_sessions, app_sessions = env
    a, hh_a, _ = await _two_orgs(client, sys_sessions)
    mine = _layout(hh_a)
    async with sys_sessions() as s:
        s.add(mine)
        await s.flush()
        await s.execute(update(Account).where(Account.id == a["expense"]).values(statement_layout_id=mine.id))
        await s.commit()
    async with app_sessions() as s:
        async with s.begin():
            await set_rls_context(s, household_id=str(hh_a), user_id=None)
            await s.delete(await s.get(StatementLayout, mine.id))
    async with sys_sessions() as s:
        assert (await s.get(Account, uuid.UUID(a["expense"]))).statement_layout_id is None
