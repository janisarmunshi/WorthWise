"""Safe defaults: production unless told otherwise, no public API docs there, browser security
headers on every response, a revoked admin cannot read the sign-up report, and a bad token gets a
plain message."""
from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import text

from app import main as app_main
from app.core.config import Settings, settings
from tests.integration.helpers import API, auth, signed


def test_settings_default_to_production(monkeypatch):
    for name in ("WW_ENV", "WW_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    fresh = Settings(_env_file=None)
    assert fresh.env == "production" and fresh.is_production
    assert fresh.debug is False


@pytest.mark.parametrize("mode", ["production", "staging", ""])
def test_the_dev_shortcut_refuses_to_start_outside_development(monkeypatch, mode):
    monkeypatch.setattr(settings, "env", mode)
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    with pytest.raises(RuntimeError, match="WW_DEV_AUTH_BYPASS"):
        app_main.create_app()


async def test_no_api_docs_in_production(monkeypatch):
    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "dev_auth_bypass", False)
    app = app_main.create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert (await c.get(path)).status_code == 404, path
        assert (await c.get("/health")).status_code == 200


async def test_every_response_carries_the_security_headers(env):
    client, _, _ = env
    for r in (await client.get("/health"), await client.get(f"{API}/me")):  # the second is a 401
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "DENY"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["strict-transport-security"].startswith("max-age=")


async def test_a_bad_token_gets_a_plain_message(env):
    client, _, _ = env
    r = await client.get(f"{API}/me", headers=auth("not-a-token"))
    assert r.status_code == 401 and r.json()["detail"] == "Sign in again"


async def test_a_revoked_admin_cannot_read_the_signup_report(env):
    client, sys_sessions, _ = env
    home = uuid.uuid4()
    iat = int(time.time()) - 60
    admin = auth(signed("padmin-rev", org_id=home, product_admin=True, iat=iat))
    assert (await client.get(f"{API}/admin/signups", headers=admin)).status_code == 200
    async with sys_sessions() as s, s.begin():
        await s.execute(
            text("INSERT INTO token_revocation (sub, org_id, not_before) VALUES (:s, :o, :nb)"),
            {"s": "padmin-rev", "o": home, "nb": datetime.fromtimestamp(iat + 1, UTC)},
        )
    assert (await client.get(f"{API}/admin/signups", headers=admin)).status_code == 401


async def test_the_entry_list_never_returns_more_than_500(env):
    client, _, _ = env
    from tests.integration.helpers import make_org

    own, _ = await make_org(client)
    assert (await client.get(f"{API}/transactions", params={"limit": 501}, headers=own)).status_code == 422


async def test_the_signup_report_works_on_the_restricted_system_role(env, monkeypatch):
    """On the server the system connection is ``ww_system``, which may read only the tables granted
    to it one by one (no ``token_revocation``). The test system connection is a superuser, so this
    test runs it under a role with just the report's own tables."""
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.core import db as core_db
    from tests.integration.helpers import TEST_DB_URL

    client, sys_sessions, _ = env
    async with sys_sessions() as s, s.begin():
        await s.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ww_system_narrow') "
            "THEN CREATE ROLE ww_system_narrow NOLOGIN BYPASSRLS; END IF; END $$"))
        await s.execute(text(
            'GRANT SELECT ON household, household_member, app_user, "transaction" TO ww_system_narrow'))
        await s.execute(text("GRANT USAGE ON SCHEMA public TO ww_system_narrow"))
        await s.execute(text("GRANT ww_system_narrow TO CURRENT_USER"))
    eng = create_async_engine(TEST_DB_URL, future=True)

    @event.listens_for(eng.sync_engine, "connect")
    def _narrow(dbapi_conn, _record):
        dbapi_conn.run_async(lambda c: c.execute("SET ROLE ww_system_narrow"))

    monkeypatch.setattr(core_db, "SystemSessionFactory",
                        async_sessionmaker(eng, expire_on_commit=False, class_=AsyncSession))
    try:
        admin = auth(signed("padmin-narrow", org_id=uuid.uuid4(), product_admin=True))
        r = await client.get(f"{API}/admin/signups", headers=admin)
        assert r.status_code == 200, r.text
    finally:
        await eng.dispose()
