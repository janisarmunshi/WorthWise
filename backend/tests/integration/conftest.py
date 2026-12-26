"""Integration fixtures: a fresh schema with RLS, request sessions running as ``ww_app``.

``env`` drives the real FastAPI app over httpx ``ASGITransport``. The app's request sessions
(``SessionFactory`` in ``app.api.deps`` and ``app.api.webhooks``) are bound to an engine whose
every new connection runs ``SET ROLE ww_app`` (NOSUPERUSER NOBYPASSRLS), so RLS policies apply
exactly as in production. The system lookup engine (``app.core.db.SystemSessionFactory``) stays
on the connecting superuser, standing in for production's BYPASSRLS role; test assertions read
through it too.
"""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api import deps, webhooks
from app.core import db as core_db
from app.core import security
from app.core.config import settings
from app.main import app as fastapi_app
from tests.integration.helpers import TEST_DB_URL, TEST_JWK, reset_database


@pytest.fixture
async def env(monkeypatch):
    admin_eng = create_async_engine(TEST_DB_URL, future=True)
    await reset_database(admin_eng)

    # Request sessions run as ww_app so RLS is enforced.
    app_eng = create_async_engine(TEST_DB_URL, future=True)

    @event.listens_for(app_eng.sync_engine, "connect")
    def _as_ww_app(dbapi_conn, _record):
        dbapi_conn.run_async(lambda c: c.execute("SET ROLE ww_app"))

    app_sessions = async_sessionmaker(app_eng, expire_on_commit=False, class_=AsyncSession)
    sys_sessions = async_sessionmaker(admin_eng, expire_on_commit=False, class_=AsyncSession)
    monkeypatch.setattr(deps, "SessionFactory", app_sessions)
    monkeypatch.setattr(webhooks, "SessionFactory", app_sessions)
    monkeypatch.setattr(core_db, "SystemSessionFactory", sys_sessions)
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    monkeypatch.setattr(settings, "env", "test")
    monkeypatch.setattr(security._jwks_cache, "get", lambda force=False: {"keys": [TEST_JWK]})

    from app.services import rate_limit

    rate_limit.reset()  # every test starts with fresh request allowances
    transport = httpx.ASGITransport(app=fastapi_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, sys_sessions, app_sessions
    fastapi_app.dependency_overrides.clear()
    await app_eng.dispose()
    await admin_eng.dispose()
