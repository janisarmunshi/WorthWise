"""Deleting your own account from CountPanda, and what the erase signals from authYantra do here.

authYantra is a MockTransport. Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import time
import uuid

import httpx
import pytest
from jose import jwt
from sqlalchemy import func, select, text

from app.main import app as fastapi_app
from app.models.household import Household
from app.models.user import AppUser
from app.services.authyantra_client import AuthYantraClient, get_authyantra_client
from tests.integration import helpers
from tests.integration.helpers import API, TEST_DB_URL, auth
from tests.integration.test_backup_restore import OWNER, _books
from tests.integration.test_webhook_receiver import _fire, wenv  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


def _token(sub, org, *, role="owner", auth_time=None, perms=OWNER):
    now = int(time.time())
    payload = {"sub": sub, "email": f"{sub}@example.com", "email_verified": True, "type": "access",
               "iss": helpers.settings.oidc_issuer, "aud": helpers.settings.oidc_audience,
               "iat": now, "exp": now + 600, "org_id": str(org), "org_role": role, "permissions": perms}
    if auth_time is not None:
        payload["auth_time"] = auth_time
    return auth(jwt.encode(payload, helpers._PRIV_PEM, algorithm="RS256", headers={"kid": helpers.KID}))


@pytest.fixture
def authyantra():
    calls: list[httpx.Request] = []
    answer = {"status": 200, "json": {"erase_on": "2026-12-21T10:00:00Z", "grace_days": 7}}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(answer["status"], json=answer["json"])

    fastapi_app.dependency_overrides[get_authyantra_client] = lambda: AuthYantraClient(
        "https://ay.test", transport=httpx.MockTransport(handler)
    )
    yield calls, answer
    fastapi_app.dependency_overrides.pop(get_authyantra_client, None)


async def test_delete_needs_a_fresh_password_and_forwards_to_authyantra(env, authyantra):
    client, _, _ = env
    calls, _ = authyantra
    org = uuid.uuid4()
    r = await client.post(f"{API}/me/delete-account", headers=_token("del-a", org))
    assert r.status_code == 403 and r.json()["detail"] == "confirm_password"
    assert calls == []

    r = await client.post(f"{API}/me/delete-account", headers=_token("del-a", org, auth_time=int(time.time()) - 30))
    assert r.status_code == 200, r.text
    assert r.json() == {"erase_on": "2026-12-21T10:00:00Z", "grace_days": 7}
    assert len(calls) == 1 and calls[0].url.path == "/auth/me/deletion"
    assert calls[0].headers["authorization"].startswith("Bearer ")


async def test_owner_of_shared_org_is_told_which_to_hand_over(env, authyantra):
    client, _, _ = env
    _, answer = authyantra
    answer.update(status=409, json={"detail": {"code": "hand_over_first", "organizations": ["Family"]}})
    r = await client.post(
        f"{API}/me/delete-account", headers=_token("del-b", uuid.uuid4(), auth_time=int(time.time()))
    )
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "hand_over_first", "organizations": ["Family"]}


async def test_closing_the_account_refuses_live_tokens_but_keeps_membership(wenv):
    client, sysdb = wenv
    org = uuid.uuid4()
    old = _token("del-s", org)
    await helpers.set_org_currency(client, old, "INR")
    assert (await _fire(client, "user.sessions_revoked", {"user_id": "del-s"})).status_code == 204
    r = await client.get(f"{API}/projects", headers=old)
    assert r.status_code == 401 and r.json()["detail"] == "token revoked"
    async with sysdb() as s:
        n = (await s.execute(text(
            "SELECT count(*) FROM household_member m JOIN app_user u ON u.id = m.user_id WHERE u.auth_subject = 'del-s'"
        ))).scalar_one()
    assert n == 1  # kept, in case they keep the account
    time.sleep(1.1)  # the marker is in whole seconds; a token from the next second passes
    assert (await client.get(f"{API}/projects", headers=_token("del-s", org))).status_code == 200  # after keeping it


async def test_user_deleted_clears_details_and_keeps_entries(wenv):
    client, sysdb = wenv
    org = uuid.uuid4()
    h = _token("del-c", org)
    await helpers.set_org_currency(client, h, "INR")
    await _books(client, h)
    r = await client.put(f"{helpers.API}/me/notifications", headers=h,
                         json={"whatsapp_number": "+919800000002", "whatsapp_opt_in": True})
    assert r.status_code == 200, r.text
    assert (await _fire(client, "user.deleted", {"user_id": "del-c"})).status_code == 204
    async with sysdb() as s:
        user = (await s.execute(select(AppUser).where(AppUser.auth_subject == "del-c"))).scalar_one()
        assert user.email is None and user.display_name is None
        assert user.whatsapp_number is None and user.whatsapp_opt_in_at is None
        hh = (await s.execute(select(Household).where(Household.auth_org_id == org))).scalar_one()
        n = (await s.execute(text("SELECT count(*) FROM transaction WHERE household_id = :h"), {"h": hh.id})).scalar_one()
        assert n == 3  # the books stay until the organization itself is erased


async def test_org_deleted_with_erase_removes_the_books(wenv):
    client, sysdb = wenv
    org = uuid.uuid4()
    h = _token("del-d", org)
    await helpers.set_org_currency(client, h, "INR")
    await _books(client, h)
    async with sysdb() as s:
        hh_id = (await s.execute(select(Household.id).where(Household.auth_org_id == org))).scalar_one()

    assert (await _fire(client, "org.deleted", {"org_id": str(org), "erase": True})).status_code == 204
    async with sysdb() as s:
        assert (await s.execute(select(func.count()).select_from(Household).where(Household.id == hh_id))).scalar_one() == 0
        for table in ("transaction", "account", "project", "recurring_entry", "vault_item"):
            exists = (await s.execute(text("SELECT to_regclass(:t)"), {"t": table})).scalar_one()
            if exists:
                n = (await s.execute(text(f'SELECT count(*) FROM "{table}" WHERE household_id = :h'), {"h": hh_id})).scalar_one()
                assert n == 0, table
    # repeated delivery is harmless
    assert (await _fire(client, "org.deleted", {"org_id": str(org), "erase": True})).status_code == 204
