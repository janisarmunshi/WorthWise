"""authYantra (OIDC) token verification.

WorthWise is a stateless resource server: every API call carries a short-lived access token issued
by authYantra. We verify the JWT signature against authYantra's published JWKS and check
``iss``/``aud``/``exp`` locally — no per-request call to the identity provider.

The JWKS is fetched lazily and cached; on an unknown ``kid`` (key rotation) the cache is refreshed
once before failing.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx
from jose import jwt
from jose.exceptions import JWTError

from app.core.config import settings


class TokenError(Exception):
    """Raised when an access token is missing, malformed, or fails verification."""


@dataclass(frozen=True)
class TokenClaims:
    """The subset of OIDC claims WorthWise relies on."""

    subject: str  # authYantra ``sub`` — the stable identity key
    email: str | None
    email_verified: bool
    phone_number: str | None
    name: str | None
    picture: str | None
    raw: dict

    @classmethod
    def from_payload(cls, payload: dict) -> TokenClaims:
        return cls(
            subject=payload["sub"],
            email=payload.get("email"),
            email_verified=bool(payload.get("email_verified", False)),
            phone_number=payload.get("phone_number"),
            name=payload.get("name"),
            picture=payload.get("picture"),
            raw=payload,
        )


class JWKSCache:
    """Tiny in-process JWKS cache with TTL + forced refresh on key miss."""

    def __init__(self, url: str, ttl_seconds: int = 3600) -> None:
        self._url = url
        self._ttl = ttl_seconds
        self._keys: dict | None = None
        self._fetched_at: float = 0.0

    def _is_stale(self) -> bool:
        return self._keys is None or (time.monotonic() - self._fetched_at) > self._ttl

    def _refresh(self) -> None:
        resp = httpx.get(self._url, timeout=5.0)
        resp.raise_for_status()
        self._keys = resp.json()
        self._fetched_at = time.monotonic()

    def get(self, *, force: bool = False) -> dict:
        if force or self._is_stale():
            self._refresh()
        assert self._keys is not None
        return self._keys


_jwks_cache = JWKSCache(settings.oidc_jwks_url)


def verify_access_token(token: str) -> TokenClaims:
    """Verify a bearer access token and return its claims, or raise ``TokenError``."""
    if not token:
        raise TokenError("missing token")

    # Dev/test only: accept "dev:<subject>[:<email>]" so the API can be exercised
    # locally (Swagger, curl) without a running authYantra. Never enabled in prod.
    if settings.dev_auth_enabled and token.startswith("dev:"):
        parts = token.split(":")
        subject = parts[1] if len(parts) > 1 and parts[1] else "dev-user"
        email = parts[2] if len(parts) > 2 and parts[2] else "dev@localhost"
        return TokenClaims.from_payload(
            {"sub": subject, "email": email, "email_verified": True, "name": "Dev User"}
        )

    try:
        unverified_header = jwt.get_unverified_header(token)
    except JWTError as exc:  # malformed token
        raise TokenError(f"malformed token: {exc}") from exc

    kid = unverified_header.get("kid")
    # Try the cached JWKS, then force-refresh once if the kid is unknown (rotation).
    for force in (False, True):
        jwks = _jwks_cache.get(force=force)
        key = _select_key(jwks, kid)
        if key is not None:
            break
    else:
        raise TokenError("no matching signing key for token kid")

    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=[unverified_header.get("alg", "RS256")],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"leeway": settings.oidc_leeway},
        )
    except JWTError as exc:
        raise TokenError(f"token verification failed: {exc}") from exc

    return TokenClaims.from_payload(payload)


def _select_key(jwks: dict, kid: str | None) -> dict | None:
    keys = jwks.get("keys", [])
    if not keys:
        return None
    if kid is None:
        return keys[0]
    for key in keys:
        if key.get("kid") == kid:
            return key
    return None
