"""The background jobs work with the permissions the system role has on the server (see system_role.py)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core import db as core_db
from app.services import notification_kinds  # noqa: F401 - registers the kinds
from app.services.notifications import KINDS, purge_old, run_notifications, send_due
from tests.integration import test_debt_reminders as debt_tests
from tests.integration.helpers import TEST_DB_URL
from tests.integration.system_role import production_system_sessions
from tests.integration.test_debt_reminders import RENT_DUE, _rent, at

mails = debt_tests.mails  # the fixture that records reminder emails

pytestmark = pytest.mark.skipif(not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests")


@pytest.fixture
async def production_role(env, monkeypatch):
    _, sys_sessions, _ = env
    factory, eng = await production_system_sessions(sys_sessions)
    yield lambda: monkeypatch.setattr(core_db, "SystemSessionFactory", factory)
    await eng.dispose()


async def test_debt_reminder_goes_with_production_system_role(env, mails, monkeypatch, production_role):
    client, sys_sessions, _ = env
    await _rent(client, sys_sessions, monkeypatch)
    production_role()
    assert await run_notifications(at(RENT_DUE + timedelta(days=1), 9, 0)) == 1
    assert mails and mails[0]["to"] == "kofi@example.com"


async def test_every_job_runs_with_production_system_role(env, mails, monkeypatch, production_role):
    """Called one by one, so a failure is raised here (run_notifications only logs it)."""
    client, sys_sessions, _ = env
    await _rent(client, sys_sessions, monkeypatch)
    production_role()
    now = at(RENT_DUE + timedelta(days=1), 9, 0)
    for kind in KINDS.values():
        await kind.produce(now)
    await send_due(now)
    await purge_old(now)
    for kind in KINDS.values():
        if kind.purge is not None:
            await kind.purge(now)
