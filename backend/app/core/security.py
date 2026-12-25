"""authYantra (OIDC) token verification.

CountPanda is a stateless resource server: every API call carries a short-lived access token issued
by authYantra. We verify the JWT signature against authYantra's published JWKS and check
``iss``/``aud``/``exp`` locally — no per-request call to the identity provider.

The JWKS is fetched lazily and cached; on an unknown ``kid`` (key rotation) the cache is refreshed
once before failing.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

import httpx
from jose import jwt
from jose.exceptions import JOSEError

from app.core.config import settings


class TokenError(Exception):
    """Raised when an access token is missing, malformed, or fails verification."""


_OWNER_PERMS = (
    "project.manage",
    "transaction.create",
    "transaction.view_shadow",
    "instrument.manage",
    "vault.read",
    "vault.manage",
    "budget.manage",
    "report.view",
    "member.manage",
    "account.manage",
    "transaction.journal",
)

# Permissions granted to ``dev:`` tokens per role (mirrors authYantra's role mapping).
DEV_ROLE_PERMISSIONS: dict[str, list[str]] = {
    "owner": list(_OWNER_PERMS),
    "admin": list(_OWNER_PERMS),
    "editor": ["transaction.create", "account.manage", "instrument.manage", "report.view"],
    "member": ["transaction.create", "report.view"],
    "viewer": ["report.view"],
    "auditor": ["transaction.journal", "report.view", "transaction.view_shadow"],
}


# Matches ``household_member.org_role`` (String(32)).
MAX_ORG_ROLE_LEN = 32


@dataclass(frozen=True)
class TokenClaims:
    """The subset of OIDC claims CountPanda relies on."""

    subject: str  # authYantra ``sub`` - the stable identity key
    email: str | None
    email_verified: bool
    phone_number: str | None
    name: str | None
    picture: str | None
    raw: dict
    org_id: uuid.UUID | None = None
    org_role: str | None = None
    permissions: frozenset[str] = frozenset()
    product_admin: bool = False
    iat: int = 0

    @classmethod
    def from_payload(cls, payload: dict) -> TokenClaims:
        subject = payload.get("sub")
        if not subject or not isinstance(subject, str):
            raise TokenError("missing sub")
        org_role = payload.get("org_role")
        if org_role is not None and (
            not isinstance(org_role, str) or len(org_role) > MAX_ORG_ROLE_LEN
        ):
            raise TokenError("malformed org_role claim")

        raw_org = payload.get("org_id")
        org_id: uuid.UUID | None = None
        if raw_org is not None:
            try:
                org_id = uuid.UUID(str(raw_org))
            except ValueError as exc:
                raise TokenError("malformed org_id claim") from exc

        perms = payload.get("permissions")
        if perms is None:
            permissions: frozenset[str] = frozenset()
        elif isinstance(perms, list) and all(isinstance(p, str) for p in perms):
            permissions = frozenset(perms)
        else:
            raise TokenError("malformed permissions claim")

        try:
            iat = int(payload.get("iat", 0))
        except (TypeError, ValueError) as exc:
            raise TokenError("malformed iat claim") from exc

        return cls(
            subject=subject,
            email=payload.get("email"),
            email_verified=bool(payload.get("email_verified", False)),
            phone_number=payload.get("phone_number"),
            name=payload.get("name"),
            picture=payload.get("picture"),
            raw=payload,
            org_id=org_id,
            org_role=org_role,
            permissions=permissions,
            product_admin=payload.get("product_admin") is True,
            iat=iat,
        )


# Minimum seconds between forced JWKS refreshes: an unknown ``kid`` is attacker-controllable, so
# without this floor every forged token would trigger an outbound fetch (amplification).
JWKS_MIN_FORCED_REFRESH_SECONDS = 30.0


class JWKSCache:
    """Tiny in-process JWKS cache with TTL + forced refresh on key miss (rate-limited)."""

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
        if force and not self._is_stale() and (
            time.monotonic() - self._fetched_at < JWKS_MIN_FORCED_REFRESH_SECONDS
        ):
            force = False  # fetched recently: serve the cached keys
        if force or self._is_stale():
            self._refresh()
        assert self._keys is not None
        return self._keys


_jwks_cache = JWKSCache(settings.oidc_jwks_url)


def verify_access_token(token: str) -> TokenClaims:
    """Verify a bearer access token and return its claims, or raise ``TokenError``."""
    if not token:
        raise TokenError("missing token")

    # Dev/test only: accept "dev:<sub>[:<email>[:<org_id>[:<role>]]]" so the API can be exercised
    # locally without a running authYantra. Requires WW_DEV_AUTH_BYPASS=true AND a dev/test env.
    if settings.dev_auth_enabled and token.startswith("dev:"):
        parts = token.split(":")
        subject = parts[1] if len(parts) > 1 and parts[1] else "dev-user"
        email = parts[2] if len(parts) > 2 and parts[2] else "dev@localhost"
        org_id = parts[3] if len(parts) > 3 and parts[3] else None
        role = parts[4] if len(parts) > 4 and parts[4] else "owner"
        if org_id is None:
            org_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "ww-dev:" + subject))
        return TokenClaims.from_payload(
            {
                "sub": subject,
                "email": email,
                "email_verified": True,
                "name": "Dev User",
                "type": "access",
                "org_id": org_id,
                "org_role": role,
                "permissions": DEV_ROLE_PERMISSIONS.get(role, []),
                "product_admin": False,
                "iat": int(time.time()),
                # development tokens count as a fresh sign-in (vault reveals need one)
                "auth_time": int(time.time()),
            }
        )

    try:
        unverified_header = jwt.get_unverified_header(token)
    except JOSEError as exc:  # malformed token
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
            algorithms=["RS256"],
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"leeway": settings.oidc_leeway},
        )
    except JOSEError as exc:
        raise TokenError(f"token verification failed: {exc}") from exc

    if payload.get("type") != "access":
        raise TokenError("not an access token")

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
