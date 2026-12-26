"""Entries received or paid in advance for a later month, and the clearing entry the app makes."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.enums import AccountType
from app.models.household import Household
from app.services import system_accounts
from tests.integration.helpers import API, TEST_DB_URL, book, make_org, post_lines

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")


async def _household_id(sysdb):
    async with sysdb() as s:
        return (await s.execute(select(Household.id))).scalars().one()


async def test_advance_accounts_are_made_once_and_locked(env):
    client, sysdb, _ = env
    own, _ = await make_org(client)
    await book(client, own)
    hid = await _household_id(sysdb)
    async with sysdb() as s, s.begin():
        got = await system_accounts.ensure_advance_received(s, hid)
        again = await system_accounts.ensure_advance_received(s, hid)
        paid = await system_accounts.ensure_advance_paid(s, hid)
        assert got.id == again.id
        assert (got.name, got.type, got.system_locked) == ("Received in advance", AccountType.liability, True)
        assert (paid.name, paid.type, paid.system_locked) == ("Paid in advance", AccountType.asset, True)
        assert got.code.startswith("2") and paid.code.startswith("1")


async def test_nobody_posts_to_advance_accounts_by_hand(env):
    client, sysdb, _ = env
    own, _ = await make_org(client)
    b = await book(client, own)
    hid = await _household_id(sysdb)
    async with sysdb() as s, s.begin():
        received = (await system_accounts.ensure_advance_received(s, hid)).id
        paid = (await system_accounts.ensure_advance_paid(s, hid)).id
    for account in (received, paid):
        for status in ("posted", "draft"):
            r = await post_lines(client, own, b["project"], [(str(account), "debit", "5"), (b["cash"], "credit", "5")], status=status)
            assert r.status_code == 400, r.text
            assert "advance" in r.json()["detail"]
