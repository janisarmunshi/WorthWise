"""Shared helpers for the token-driven integration tests (see ``conftest.py`` for ``env``).

Tokens: ``dev:<sub>:<email>:<org>:<role>`` tokens (``settings.dev_auth_bypass=True``) for ordinary
members; RS256 tokens signed by a test key (JWKS patched by ``env``) when a test needs
``product_admin``, a fixed ``iat``, custom permissions or no ``org_role``.
"""

from __future__ import annotations

import os
import time
import uuid

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwk, jwt

from app.core.config import settings

TEST_DB_URL = os.getenv("WW_TEST_DATABASE_URL")
API = settings.api_prefix
KID = "ctx-test-kid"

_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIV_PEM = _key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
_PUB_PEM = _key.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
)
TEST_JWK = {
    k: (v.decode() if isinstance(v, bytes) else v)
    for k, v in jwk.construct(_PUB_PEM, "RS256").to_dict().items()
}
TEST_JWK.update(kid=KID, use="sig")


def signed(
    sub: str,
    *,
    org_id=None,
    org_role=None,
    permissions=(),
    product_admin=False,
    iat: int | None = None,
) -> str:
    now = int(time.time())
    payload = {
        "sub": sub,
        "email": f"{sub}@example.com",
        "email_verified": True,
        "name": sub,
        "type": "access",
        "iss": settings.oidc_issuer,
        "aud": settings.oidc_audience,
        "iat": iat if iat is not None else now,
        "exp": now + 600,
        "permissions": list(permissions),
        "product_admin": product_admin,
    }
    if org_id is not None:
        payload["org_id"] = str(org_id)
    if org_role is not None:
        payload["org_role"] = org_role
    return jwt.encode(payload, _PRIV_PEM, algorithm="RS256", headers={"kid": KID})


def dev(sub: str, org: uuid.UUID, role: str) -> str:
    return f"dev:{sub}:{sub}@example.com:{org}:{role}"


def auth(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **extra}
