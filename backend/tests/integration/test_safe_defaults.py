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


@pytest.mark.parametrize("env", ["production", "staging", ""])
def test_the_dev_shortcut_refuses_to_start_outside_development(monkeypatch, env):
    monkeypatch.setattr(settings, "env", env)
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
