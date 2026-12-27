"""Token verification hardening: type check, org claims, explicit dev bypass. Pure, no DB."""

from __future__ import annotations

import json
import time
import uuid

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwk, jwt

from app.core import security
from app.core.config import Settings, settings
from app.core.security import DEV_ROLE_PERMISSIONS, TokenError, verify_access_token

KID = "test-kid"
AUD = settings.oidc_audience
ISS = settings.oidc_issuer

_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PRIV_PEM = _key.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
).decode()
_PUB_PEM = _key.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
)
_JWK = {
    k: (v.decode() if isinstance(v, bytes) else v)
    for k, v in jwk.construct(_PUB_PEM, "RS256").to_dict().items()
}
_JWK.update(kid=KID, use="sig")


@pytest.fixture(autouse=True)
def _jwks(monkeypatch):
    monkeypatch.setattr(security._jwks_cache, "get", lambda force=False: {"keys": [_JWK]})


def sign(extra: dict | None = None, **overrides) -> str:
    now = int(time.time())
    payload = {
        "sub": "user-1",
        "iss": ISS,
        "aud": AUD,
        "iat": now,
        "exp": now + 300,
        "jti": str(uuid.uuid4()),
        "type": "access",
    }
    payload.update(extra or {})
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, _PRIV_PEM, algorithm="RS256", headers={"kid": KID})


def test_valid_access_token_accepted():
    assert verify_access_token(sign()).subject == "user-1"


def test_rejects_token_without_type():
    with pytest.raises(TokenError, match="not an access token"):
        verify_access_token(sign(type=None))


def test_rejects_refresh_type():
    with pytest.raises(TokenError, match="not an access token"):
        verify_access_token(sign(type="refresh"))


def test_rejects_id_token_shape():
    with pytest.raises(TokenError):
        verify_access_token(sign(type=None, email="a@b.c", nonce="n"))


def test_parses_org_claims():
    oid = uuid.uuid4()
    c = verify_access_token(
        sign(
            org_id=str(oid),
            org_role="editor",
            permissions=["report.view"],
            product_admin=False,
        )
    )
    assert c.org_id == oid
    assert c.org_role == "editor"
    assert "report.view" in c.permissions
    assert c.product_admin is False
    assert isinstance(c.iat, int)


def test_product_admin_true():
    assert verify_access_token(sign(product_admin=True)).product_admin is True


def test_missing_optional_claims_default():
    c = verify_access_token(sign())
    assert c.org_id is None
    assert c.org_role is None
    assert c.permissions == frozenset()
    assert c.product_admin is False


def test_malformed_org_id_is_token_error():
    with pytest.raises(TokenError):
        verify_access_token(sign(org_id="not-a-uuid"))


def test_non_list_permissions_is_token_error():
    with pytest.raises(TokenError):
        verify_access_token(sign(permissions="report.view"))


def test_empty_permissions_list():
    assert verify_access_token(sign(permissions=[])).permissions == frozenset()


def test_wrong_audience_rejected():
    with pytest.raises(TokenError):
        verify_access_token(sign(aud="someone-else"))


def _b64(d: dict) -> str:
    import base64

    return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()


@pytest.mark.parametrize("alg", ["HS256", "none"])
def test_forged_header_alg_is_token_error(alg):
    tok = f"{_b64({'alg': alg, 'typ': 'JWT', 'kid': KID})}.{_b64({'sub': 'x', 'type': 'access'})}.c2ln"
    with pytest.raises(TokenError):
        verify_access_token(tok)


@pytest.mark.parametrize("tok", ["garbage", "a.b.c", "....", "é.x.y"])
def test_garbage_token_is_token_error(tok):
    with pytest.raises(TokenError):
        verify_access_token(tok)


def test_missing_sub_is_token_error():
    with pytest.raises(TokenError, match="missing sub"):
        verify_access_token(sign(sub=None))


def test_non_string_org_role_is_token_error():
    with pytest.raises(TokenError):
        verify_access_token(sign(org_role=5))


def test_overlong_org_role_is_token_error():
    assert verify_access_token(sign(org_role="r" * 32)).org_role == "r" * 32
    with pytest.raises(TokenError, match="malformed org_role"):
        verify_access_token(sign(org_role="r" * 33))


def test_overlong_dev_org_role_is_token_error(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    with pytest.raises(TokenError, match="malformed org_role"):
        verify_access_token(f"dev:u:u@x:{uuid.uuid4()}:{'r' * 33}")


# --- dev bypass -------------------------------------------------------------------------


def test_dev_bypass_requires_flag(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "dev_auth_bypass", False)
    with pytest.raises(TokenError):
        verify_access_token("dev:x")


def test_dev_token_all_parts(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    oid = uuid.uuid4()
    c = verify_access_token(f"dev:sub1:me@x.io:{oid}:viewer")
    assert c.subject == "sub1"
    assert c.email == "me@x.io"
    assert c.org_id == oid
    assert c.org_role == "viewer"
    assert c.permissions == frozenset({"report.view"})
    assert c.product_admin is False
    assert abs(c.iat - time.time()) < 5


def test_dev_token_sub_only(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    c = verify_access_token("dev:sub2")
    assert c.org_id == uuid.uuid5(uuid.NAMESPACE_URL, "ww-dev:sub2")
    assert c.org_role == "owner"
    assert c.permissions == frozenset(DEV_ROLE_PERMISSIONS["owner"])
    assert "member.manage" in c.permissions


def test_dev_unknown_role_has_no_permissions(monkeypatch):
    monkeypatch.setattr(settings, "env", "development")
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    c = verify_access_token(f"dev:s:e@x.io:{uuid.uuid4()}:wizard")
    assert c.permissions == frozenset()


def test_dev_auth_enabled_matrix():
    assert Settings(env="development", dev_auth_bypass=True).dev_auth_enabled
    assert Settings(env="test", dev_auth_bypass=True).dev_auth_enabled
    assert not Settings(env="development", dev_auth_bypass=False).dev_auth_enabled
    assert not Settings(env="production", dev_auth_bypass=True).dev_auth_enabled


def test_production_refuses_bypass(monkeypatch):
    from app.main import create_app

    monkeypatch.setattr(settings, "env", "production")
    monkeypatch.setattr(settings, "dev_auth_bypass", True)
    with pytest.raises(RuntimeError, match="WW_DEV_AUTH_BYPASS works only with WW_ENV=development or test"):
        create_app()
