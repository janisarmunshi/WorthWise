"""Thin client for the authYantra API, called with the caller's own bearer token.

CountPanda holds no service credential for authYantra: the org roster is fetched by forwarding the
caller's CountPanda access token, which authYantra's internal verifier accepts (``type=access``,
``aud`` ignored) and authorizes with its own org-admin check.
"""

from __future__ import annotations

import uuid

import httpx

from app.core.config import settings

DEFAULT_TIMEOUT = 5.0


class AuthYantraError(Exception):
    """authYantra rejected the caller (401/403); ``status_code`` is the upstream status."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"authYantra returned {status_code}")
        self.status_code = status_code


class AuthYantraRefused(Exception):
    """authYantra answered with a client error and a reason worth showing (e.g. already a member)."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.raw: object = detail  # the upstream detail as sent (may be an object)


class AuthYantraUnavailable(Exception):
    """authYantra could not be reached, timed out, or answered with an unusable response."""


class AuthYantraClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._transport = transport

    async def list_org_members(self, org_id: uuid.UUID, bearer: str) -> list[dict]:
        """``GET /orgs/{org_id}/members`` as the caller; returns authYantra's member dicts."""
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url, timeout=self.timeout, transport=self._transport
            ) as client:
                response = await client.get(
                    f"/orgs/{org_id}/members",
                    headers={"Authorization": f"Bearer {bearer}"},
                )
        except httpx.HTTPError as exc:  # connect errors, timeouts, protocol errors
            raise AuthYantraUnavailable(str(exc)) from exc

        if response.status_code in (401, 403):
            raise AuthYantraError(response.status_code)
        if response.status_code != 200:
            raise AuthYantraUnavailable(f"authYantra returned {response.status_code}")
        try:
            members = response.json()
        except ValueError as exc:
            raise AuthYantraUnavailable("authYantra returned invalid JSON") from exc
        if not isinstance(members, list) or not all(isinstance(m, dict) for m in members):
            raise AuthYantraUnavailable("authYantra returned an unexpected payload")
        return members


async def _send(client: AuthYantraClient, method: str, path: str, bearer: str, body: dict | None = None):
    try:
        async with httpx.AsyncClient(
            base_url=client.base_url, timeout=client.timeout, transport=client._transport
        ) as http:
            response = await http.request(
                method, path, json=body, headers={"Authorization": f"Bearer {bearer}"}
            )
    except httpx.HTTPError as exc:
        raise AuthYantraUnavailable(str(exc)) from exc
    if response.status_code in (401, 403):
        raise AuthYantraError(response.status_code)
    if 400 <= response.status_code < 500:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        refused = AuthYantraRefused(response.status_code, detail if isinstance(detail, str) else "refused")
        refused.raw = detail
        raise refused
    if response.status_code != 200:
        raise AuthYantraUnavailable(f"authYantra returned {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise AuthYantraUnavailable("authYantra returned invalid JSON") from exc


async def invite_member(
    client: AuthYantraClient, org_id: uuid.UUID, bearer: str, email: str, role: str
) -> dict:
    """``POST /orgs/{org_id}/invite`` as the caller (authYantra emails the invitation)."""
    data = await _send(client, "POST", f"/orgs/{org_id}/invite", bearer, {"email": email, "role": role})
    if not isinstance(data, dict):
        raise AuthYantraUnavailable("authYantra returned an unexpected payload")
    return data


async def role_catalogs(client: AuthYantraClient, org_id: uuid.UUID, bearer: str) -> list[dict]:
    """``GET /orgs/{org_id}/role-catalogs``: the roles this org can hand out, per app."""
    data = await _send(client, "GET", f"/orgs/{org_id}/role-catalogs", bearer)
    if not isinstance(data, list):
        raise AuthYantraUnavailable("authYantra returned an unexpected payload")
    return data


class HandOverFirst(Exception):
    """The person owns organizations other people use; they must hand them over before deleting."""

    def __init__(self, organizations: list[str]) -> None:
        super().__init__("hand over organizations first")
        self.organizations = organizations


async def request_account_deletion(client: AuthYantraClient, bearer: str) -> dict:
    """``POST /auth/me/deletion`` as the caller: closes the account now, erases it after the grace period."""
    try:
        data = await _send(client, "POST", "/auth/me/deletion", bearer)
    except AuthYantraRefused as exc:
        raw = getattr(exc, "raw", None)
        if exc.status_code == 409 and isinstance(raw, dict):
            orgs = raw.get("organizations")
            names = [str(o) for o in orgs] if isinstance(orgs, list) else []
            raise HandOverFirst(names) from exc
        raise
    if not isinstance(data, dict) or "erase_on" not in data:
        raise AuthYantraUnavailable("authYantra returned an unexpected payload")
    return data


def get_authyantra_client() -> AuthYantraClient:
    """FastAPI dependency; tests override it with a ``MockTransport``-backed client."""
    return AuthYantraClient(settings.authyantra_base_url)
