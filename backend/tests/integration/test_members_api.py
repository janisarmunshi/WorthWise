"""Members API: authYantra roster proxy merged with local project/shadow grants.

authYantra is replaced by an ``httpx.MockTransport``-backed ``AuthYantraClient`` injected through
the ``get_authyantra_client`` dependency. Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import func, select

from app.main import app as fastapi_app
from app.models.household import MemberProjectAccess
from app.services.authyantra_client import AuthYantraClient, get_authyantra_client
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed, set_org_currency

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

EXPECTED_MANAGE = (
    "https://auth.marketmantra.tech/organizations/{org}"
    "?return_to=https%3A%2F%2Fworthwise.marketmantra.tech%2Fmembers"
)


def _ay_member(sub, role, *, active=True, name=None):
    return {
        "user_id": sub,
        "email": f"{sub}@ay.example",
        "username": sub,
        "display_name": name or sub.title(),
        "role": role,
        "is_active": active,
    }


def _roster():
    return [
        _ay_member("own", "owner"),
        _ay_member("ed", "editor"),
        _ay_member("newbie", "viewer", active=False, name="New Person"),
    ]


def _install(handler) -> list[httpx.Request]:
    """Inject a MockTransport authYantra; returns the list of requests it received."""
    seen: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    client = AuthYantraClient("https://ay.test", transport=httpx.MockTransport(recording))
    fastapi_app.dependency_overrides[get_authyantra_client] = lambda: client
    return seen


async def _setup(client):
    """Owner + signed-in editor in one org, two projects, and a foreign org's project."""
    org = uuid.uuid4()
    own, ed = dev("own", org, "owner"), dev("ed", org, "editor")
    await set_org_currency(client, auth(own))
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=auth(own))).json()
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=auth(own))).json()
    assert (await client.get(f"{API}/projects", headers=auth(ed))).status_code == 200
    other = dev("other", uuid.uuid4(), "owner")
    await set_org_currency(client, auth(other))
    x = (await client.post(f"{API}/projects", json={"name": "X"}, headers=auth(other))).json()
    return org, own, ed, a["id"], b["id"], x["id"]


async def _access_rows(sysdb) -> int:
    async with sysdb() as s:
        return (await s.execute(select(func.count()).select_from(MemberProjectAccess))).scalar()


async def test_roster_merges_authyantra_with_local_grants(env):
    client, _, _ = env
    org, own, _ed, a, _b, _x = await _setup(client)
    seen = _install(lambda r: httpx.Response(200, json=_roster()))

    r = await client.patch(
        f"{API}/members/ed/access",
        json={
            "can_view_shadow": True,
            "project_access": [{"project_id": a, "access_level": "viewer"}],
        },
        headers=auth(own),
    )
    assert r.status_code == 200, r.text

    r = await client.get(f"{API}/members", headers=auth(own))
    assert r.status_code == 200, r.text
    # The caller's own raw bearer is forwarded to authYantra's org-members endpoint.
    assert len(seen) == 1
    assert seen[0].url.path == f"/orgs/{org}/members"
    assert seen[0].headers["authorization"] == f"Bearer {own}"

    by_sub = {m["sub"]: m for m in r.json()}
    assert set(by_sub) == {"own", "ed", "newbie"}
    manage = EXPECTED_MANAGE.format(org=org)

    assert by_sub["ed"] == {
        "sub": "ed",
        "email": "ed@ay.example",
        "display_name": "Ed",
        "org_role": "editor",
        "is_active": True,
        "has_signed_in": True,
        "can_view_shadow": True,
        "project_access": [{"project_id": a, "access_level": "viewer", "can_view_shadow": None}],
        "manage_url": manage,
    }
    # Listed in authYantra but never signed in to WorthWise: empty local grants.
    assert by_sub["newbie"] == {
        "sub": "newbie",
        "email": "newbie@ay.example",
        "display_name": "New Person",
        "org_role": "viewer",
        "is_active": False,
        "has_signed_in": False,
        "can_view_shadow": False,
        "project_access": [],
        "manage_url": manage,
    }
    assert by_sub["own"]["has_signed_in"] is True
    assert by_sub["own"]["org_role"] == "owner"


async def test_manage_url_exact_encoding(env):
    client, _, _ = env
    org, own, *_ = await _setup(client)
    _install(lambda r: httpx.Response(200, json=_roster()))
    r = await client.get(f"{API}/members", headers=auth(own))
    assert r.status_code == 200
    assert {m["manage_url"] for m in r.json()} == {
        f"https://auth.marketmantra.tech/organizations/{org}"
        "?return_to=https%3A%2F%2Fworthwise.marketmantra.tech%2Fmembers"
    }


async def test_members_requires_member_manage(env):
    client, _, _ = env
    _org, _own, ed, *_ = await _setup(client)
    seen = _install(lambda r: httpx.Response(200, json=_roster()))
    r = await client.get(f"{API}/members", headers=auth(ed))
    assert r.status_code == 403
    assert r.json()["detail"] == "missing permission: member.manage"
    assert seen == []


async def test_authyantra_403_passes_through(env):
    client, _, _ = env
    _org, own, *_ = await _setup(client)
    _install(lambda r: httpx.Response(403, json={"detail": "not an org admin"}))
    r = await client.get(f"{API}/members", headers=auth(own))
    assert r.status_code == 403


async def test_authyantra_401_maps_to_502(env):
    client, _, _ = env
    _org, own, *_ = await _setup(client)
    _install(lambda r: httpx.Response(401, json={"detail": "bad token"}))
    r = await client.get(f"{API}/members", headers=auth(own))
    assert r.status_code == 502


async def test_network_error_is_502(env):
    client, _, _ = env
    _org, own, *_ = await _setup(client)

    def boom(request):
        raise httpx.ConnectError("refused", request=request)

    _install(boom)
    r = await client.get(f"{API}/members", headers=auth(own))
    assert r.status_code == 502
    assert r.json()["detail"] == "identity provider unavailable"


async def test_product_admin_acting_as_can_list(env):
    client, _, _ = env
    org, *_ = await _setup(client)
    seen = _install(lambda r: httpx.Response(200, json=_roster()))
    admin = signed("padmin", org_id=uuid.uuid4(), product_admin=True)
    r = await client.get(f"{API}/members", headers=auth(admin, **{"X-Act-As-Org": str(org)}))
    assert r.status_code == 200, r.text
    assert seen[0].url.path == f"/orgs/{org}/members"
    assert seen[0].headers["authorization"] == f"Bearer {admin}"
    assert {m["sub"] for m in r.json()} == {"own", "ed", "newbie"}


async def test_patch_self_is_400(env):
    client, _, _ = env
    _org, own, *_ = await _setup(client)
    r = await client.patch(
        f"{API}/members/own/access", json={"can_view_shadow": True}, headers=auth(own)
    )
    assert r.status_code == 400


async def test_patch_not_yet_signed_in_keeps_access_and_strangers_are_404(env):
    client, _, _ = env
    _install(lambda r: httpx.Response(200, json=_roster()))
    _org, own, *_ = await _setup(client)
    # in the authYantra roster but has not opened WorthWise: access is kept for their first visit
    r = await client.patch(
        f"{API}/members/newbie/access", json={"can_view_shadow": True}, headers=auth(own)
    )
    assert r.status_code == 200, r.text
    assert r.json()["has_signed_in"] is False and r.json()["can_view_shadow"] is True
    # A member of ANOTHER org is not a member here.
    r = await client.patch(
        f"{API}/members/other/access", json={"can_view_shadow": True}, headers=auth(own)
    )
    assert r.status_code == 404


async def test_patch_foreign_project_is_400(env):
    client, sysdb, _ = env
    _org, own, _ed, a, _b, x = await _setup(client)
    r = await client.patch(
        f"{API}/members/ed/access",
        json={
            "project_access": [
                {"project_id": a, "access_level": "editor"},
                {"project_id": x, "access_level": "viewer"},
            ]
        },
        headers=auth(own),
    )
    assert r.status_code == 400
    assert await _access_rows(sysdb) == 0, "a rejected PATCH must write nothing"


async def test_patch_requires_member_manage(env):
    client, _, _ = env
    _org, _own, ed, *_ = await _setup(client)
    r = await client.patch(
        f"{API}/members/own/access", json={"can_view_shadow": True}, headers=auth(ed)
    )
    assert r.status_code == 403


async def test_patch_upserts_and_deletes_listed_projects_only(env):
    client, sysdb, _ = env
    _org, own, _ed, a, b, _x = await _setup(client)
    url = f"{API}/members/ed/access"

    r = await client.patch(
        url,
        json={
            "project_access": [
                {"project_id": a, "access_level": "viewer"},
                {"project_id": b, "access_level": "editor", "can_view_shadow": True},
            ]
        },
        headers=auth(own),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sub"] == "ed" and body["org_role"] == "editor" and body["has_signed_in"]
    assert body["can_view_shadow"] is False  # omitted from the body -> unchanged
    got = {
        (p["project_id"], p["access_level"], p["can_view_shadow"]) for p in body["project_access"]
    }
    assert got == {(a, "viewer", None), (b, "editor", True)}

    # Only A is listed: A is upgraded, B is untouched.
    r = await client.patch(
        url,
        json={"project_access": [{"project_id": a, "access_level": "manager"}]},
        headers=auth(own),
    )
    assert {(p["project_id"], p["access_level"]) for p in r.json()["project_access"]} == {
        (a, "manager"),
        (b, "editor"),
    }

    # "none" with no shadow override deletes the row; "none" with an override keeps it.
    r = await client.patch(
        url,
        json={
            "project_access": [
                {"project_id": a, "access_level": "none"},
                {"project_id": b, "access_level": "none", "can_view_shadow": False},
            ]
        },
        headers=auth(own),
    )
    assert r.status_code == 200
    assert r.json()["project_access"] == [
        {"project_id": b, "access_level": "none", "can_view_shadow": False}
    ]
    assert await _access_rows(sysdb) == 1


# ── R34: owner implies can_view_shadow; owners' access flags are not editable ──


async def _shadow_flag(sysdb, sub: str) -> bool:
    from app.models.household import HouseholdMember
    from app.models.user import AppUser

    async with sysdb() as s:
        return (
            await s.execute(
                select(HouseholdMember.can_view_shadow)
                .join(AppUser, AppUser.id == HouseholdMember.user_id)
                .where(AppUser.auth_subject == sub)
            )
        ).scalar_one()


async def test_owner_member_row_can_view_shadow(env):
    client, sysdb, _ = env
    org, _own, _ed, *_ = await _setup(client)
    assert await _shadow_flag(sysdb, "own") is True
    assert await _shadow_flag(sysdb, "ed") is False
    # editor promoted to owner in authYantra -> next request flips the flag
    r = await client.get(f"{API}/projects", headers=auth(dev("ed", org, "owner")))
    assert r.status_code == 200, r.text
    assert await _shadow_flag(sysdb, "ed") is True


async def test_patch_owner_access_is_409(env):
    client, sysdb, _ = env
    org, _own, _ed, a, *_ = await _setup(client)
    adm = dev("adm", org, "admin")
    for body in (
        {"can_view_shadow": False},
        {"project_access": [{"project_id": a, "access_level": "none"}]},
    ):
        r = await client.patch(f"{API}/members/own/access", json=body, headers=auth(adm))
        assert r.status_code == 409, r.text
    assert await _shadow_flag(sysdb, "own") is True


async def test_demoted_owner_loses_can_view_shadow(env):
    client, sysdb, _ = env
    org, _own, _ed, *_ = await _setup(client)
    r = await client.get(f"{API}/projects", headers=auth(dev("ed", org, "owner")))
    assert r.status_code == 200 and await _shadow_flag(sysdb, "ed") is True
    r = await client.get(f"{API}/projects", headers=auth(dev("ed", org, "editor")))
    assert r.status_code == 200, r.text
    assert await _shadow_flag(sysdb, "ed") is False
