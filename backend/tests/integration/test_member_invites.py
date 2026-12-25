"""Inviting from CountPanda with project access, and access set before someone's first visit.

authYantra is a MockTransport. Opt-in via ``WW_TEST_DATABASE_URL`` (see conftest).
"""

from __future__ import annotations

import json
import uuid

import httpx
import pytest

from app.main import app as fastapi_app
from app.services.authyantra_client import AuthYantraClient, get_authyantra_client
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, set_org_currency, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)

MEMBER = ["transaction.create", "report.view"]


def _install(roster, invites):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/invite"):
            body = json.loads(request.content)
            if body["email"] == "taken@example.com":
                return httpx.Response(400, json={"detail": "User is already a member of this organization"})
            invites.append(body)
            return httpx.Response(200, json={"invited_email": body["email"], "invite_type": "signup"})
        if request.url.path.endswith("/role-catalogs"):
            return httpx.Response(200, json=[{"app_id": "a", "app_name": "CountPanda", "roles": [
                {"role": r, "builtin": True} for r in ("owner", "admin", "editor", "member", "viewer", "auditor")
            ] + [{"role": "accountant", "builtin": False}]}])
        return httpx.Response(200, json=roster)

    client = AuthYantraClient("https://ay.test", transport=httpx.MockTransport(handler))
    fastapi_app.dependency_overrides[get_authyantra_client] = lambda: client


async def _org(client):
    org = uuid.uuid4()
    own = dev("own", org, "owner")
    await set_org_currency(client, auth(own))
    a = (await client.post(f"{API}/projects", json={"name": "A"}, headers=auth(own))).json()["id"]
    b = (await client.post(f"{API}/projects", json={"name": "B"}, headers=auth(own))).json()["id"]
    return org, own, a, b


async def test_invite_sends_through_authyantra_and_access_applies_on_first_visit(env):
    client, _, _ = env
    invites: list = []
    roster = [{"user_id": "own", "email": "own@example.com", "role": "owner", "is_active": True}]
    _install(roster, invites)
    org, own, a, b = await _org(client)
    r = await client.post(f"{API}/members/invite", headers=auth(own), json={
        "email": "New@Example.com", "role": "member", "can_view_shadow": False,
        "project_access": [{"project_id": a, "access_level": "editor"}, {"project_id": b, "access_level": "viewer"}],
    })
    assert r.status_code == 201, r.text
    assert invites == [{"email": "new@example.com", "role": "member"}]

    # they register in authYantra and open CountPanda: the chosen access is already there
    newcomer = signed("newsub", org_id=org, org_role="member", permissions=MEMBER)
    # the signed helper uses "<sub>@example.com" as the email
    roster.append({"user_id": "newsub", "email": "newsub@example.com", "role": "member", "is_active": True})
    r = await client.post(f"{API}/members/invite", headers=auth(own), json={
        "email": "newsub@example.com", "role": "member",
        "project_access": [{"project_id": a, "access_level": "editor"}],
    })
    assert r.status_code == 201
    names = [p["name"] for p in (await client.get(f"{API}/projects", headers=auth(newcomer))).json()]
    assert names == ["A"]


async def test_access_for_a_roster_member_who_has_not_opened_worthwise(env):
    client, _, _ = env
    roster = [
        {"user_id": "own", "email": "own@example.com", "role": "owner", "is_active": True},
        {"user_id": "late", "email": "late@example.com", "role": "member", "is_active": True},
    ]
    _install(roster, [])
    org, own, a, b = await _org(client)
    r = await client.patch(f"{API}/members/late/access", headers=auth(own),
                           json={"project_access": [{"project_id": b, "access_level": "editor"}]})
    assert r.status_code == 200, r.text
    listed = {m["sub"]: m for m in (await client.get(f"{API}/members", headers=auth(own))).json()}
    assert listed["late"]["has_signed_in"] is False
    assert [(g["project_id"], g["access_level"]) for g in listed["late"]["project_access"]] == [(b, "editor")]
    late = signed("late", org_id=org, org_role="member", permissions=MEMBER)
    names = [p["name"] for p in (await client.get(f"{API}/projects", headers=auth(late))).json()]
    assert names == ["B"]
    # applied once: the member row now holds it, and the list shows them as signed in
    listed = {m["sub"]: m for m in (await client.get(f"{API}/members", headers=auth(own))).json()}
    assert listed["late"]["has_signed_in"] is True
    assert [(g["project_id"], g["access_level"]) for g in listed["late"]["project_access"]] == [(b, "editor")]


async def test_invite_reports_authyantra_refusal(env):
    client, _, _ = env
    _install([], [])
    _org_id, own, *_ = await _org(client)
    r = await client.post(f"{API}/members/invite", headers=auth(own), json={"email": "taken@example.com", "role": "member"})
    assert r.status_code == 400 and "already a member" in r.json()["detail"]


async def test_invite_cannot_make_an_owner_or_use_foreign_projects(env):
    client, _, _ = env
    _install([], [])
    _org_id, own, *_ = await _org(client)
    r = await client.post(f"{API}/members/invite", headers=auth(own), json={"email": "x@example.com", "role": "owner"})
    assert r.status_code == 400
    r = await client.post(f"{API}/members/invite", headers=auth(own), json={
        "email": "x@example.com", "role": "member",
        "project_access": [{"project_id": str(uuid.uuid4()), "access_level": "editor"}]})
    assert r.status_code == 400


async def test_only_admins_invite(env):
    client, _, _ = env
    _install([], [])
    org, own, *_ = await _org(client)
    mem = signed("m1", org_id=org, org_role="member", permissions=MEMBER)
    r = await client.post(f"{API}/members/invite", headers=auth(mem), json={"email": "x@example.com", "role": "member"})
    assert r.status_code == 403


async def test_roles_for_the_invite_form_leave_out_owner(env):
    client, _, _ = env
    _install([], [])
    _org_id, own, *_ = await _org(client)
    roles = [r["role"] for r in (await client.get(f"{API}/members/roles", headers=auth(own))).json()]
    assert "owner" not in roles and {"member", "auditor", "accountant"} <= set(roles)
