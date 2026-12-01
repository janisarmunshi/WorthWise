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


# --- currency setup ------------------------------------------------------------------------------

EDITOR_PERMS = ("transaction.create", "instrument.manage", "report.view")


async def set_org_currency(client, headers: dict, code: str = "INR") -> None:
    """A new organisation has no currency until its owner picks one."""
    r = await client.put(
        f"{API}/households/current/base-currency", json={"base_currency": code}, headers=headers
    )
    assert r.status_code == 200, r.text


async def make_org(client, *, currency: str | None = "USD") -> tuple[dict, uuid.UUID]:
    """``(owner headers, org id)`` for a fresh organisation."""
    org = uuid.uuid4()
    own = auth(dev(f"own-{org.hex[:8]}", org, "owner"))
    assert (await client.get(f"{API}/me", headers=own)).status_code == 200
    if currency is not None:
        await set_org_currency(client, own, currency)
    return own, org


async def make_project(client, headers, name: str, currency: str | None = None) -> str:
    body = {"name": name} | ({"base_currency": currency} if currency else {})
    r = await client.post(f"{API}/projects", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def accounts_by_code(client, headers) -> dict[str, dict]:
    r = await client.get(f"{API}/accounts", headers=headers)
    assert r.status_code == 200, r.text
    return {a["code"]: a for a in r.json()}


async def make_account(client, headers, name: str, type_: str | None = None, **extra) -> dict:
    body = {"name": name, **extra} | ({"type": type_} if type_ else {})
    r = await client.post(f"{API}/accounts", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def book(client, headers, name: str = "Book", currency: str | None = None) -> dict:
    """A project plus the seeded leaf accounts tests post to."""
    project = await make_project(client, headers, name, currency)
    codes = await accounts_by_code(client, headers)
    return {
        "project": project,
        "cash": codes["1120"]["id"],
        "expense": codes["5300"]["id"],
        "income": codes["4100"]["id"],
        "card": codes["2100"]["id"],
        "codes": {code: a["id"] for code, a in codes.items()},
    }


async def add_rate(client, headers, base: str, quote: str, rate: str, day: str) -> dict:
    body = {"base_currency": base, "quote_currency": quote, "rate": rate, "as_of_date": day}
    r = await client.post(f"{API}/exchange-rates", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


async def post_lines(
    client, headers, project: str, lines: list[tuple[str, str, str]], *, currency: str = "USD",
    day: str = "2026-03-05", status: str = "posted", **extra,
):
    """``lines`` are ``(account_id, "debit"|"credit", amount)``. Returns the response."""
    body = {
        "project_id": project, "date": day, "currency": currency, "status": status,
        "lines": [{"account_id": a, "direction": d, "amount": m} for a, d, m in lines], **extra,
    }
    return await client.post(f"{API}/transactions", json=body, headers=headers)


async def post_txn(
    client, headers, b: dict, amount: str, *, debit: str | None = None,
    credit: str | None = None, **kwargs,
):
    """An expense paid from cash, unless other accounts are given."""
    lines = [(debit or b["expense"], "debit", amount), (credit or b["cash"], "credit", amount)]
    return await post_lines(client, headers, b["project"], lines, **kwargs)
