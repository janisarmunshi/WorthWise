"""``AuthYantraClient`` forwards the caller's bearer and maps upstream failures (MockTransport)."""

from __future__ import annotations

import uuid

import httpx
import pytest

from app.services.authyantra_client import (
    AuthYantraClient,
    AuthYantraError,
    AuthYantraUnavailable,
)

ORG = uuid.UUID("11111111-2222-3333-4444-555555555555")


def _client(handler) -> AuthYantraClient:
    return AuthYantraClient("https://ay.test", transport=httpx.MockTransport(handler))


async def test_list_org_members_forwards_bearer():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=[{"user_id": "u1", "role": "owner"}])

    out = await _client(handler).list_org_members(ORG, "tok-123")
    assert out == [{"user_id": "u1", "role": "owner"}]
    assert seen == {"url": f"https://ay.test/orgs/{ORG}/members", "auth": "Bearer tok-123"}


@pytest.mark.parametrize("code", [401, 403])
async def test_auth_failures_raise_authyantra_error(code):
    with pytest.raises(AuthYantraError) as exc:
        await _client(lambda r: httpx.Response(code, json={"detail": "no"})).list_org_members(
            ORG, "t"
        )
    assert exc.value.status_code == code


async def test_network_error_is_unavailable():
    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(AuthYantraUnavailable):
        await _client(handler).list_org_members(ORG, "t")


async def test_timeout_is_unavailable():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AuthYantraUnavailable):
        await _client(handler).list_org_members(ORG, "t")


async def test_server_error_and_bad_payload_are_unavailable():
    with pytest.raises(AuthYantraUnavailable):
        await _client(lambda r: httpx.Response(500)).list_org_members(ORG, "t")
    with pytest.raises(AuthYantraUnavailable):
        await _client(lambda r: httpx.Response(200, json={"not": "a list"})).list_org_members(
            ORG, "t"
        )


def test_default_timeout_is_five_seconds():
    assert AuthYantraClient("https://ay.test").timeout == 5.0
