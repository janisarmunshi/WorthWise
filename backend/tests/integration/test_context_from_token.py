"""``get_context`` derives tenant, membership and permissions from the authYantra token.

Drives the real FastAPI app over httpx ``ASGITransport``. Opt-in via ``WW_TEST_DATABASE_URL``.

RLS is enforced: the app's request sessions (``app.api.deps.SessionFactory``) are bound to an
engine whose every new connection runs ``SET ROLE ww_app`` (a NOSUPERUSER NOBYPASSRLS role), so the
household / household_member / audit_log policies apply exactly as in production. The system
lookup engine (``app.core.db.SystemSessionFactory``) stays on the connecting superuser, standing in
for production's BYPASSRLS role. Test assertions read the DB through that superuser engine too.

Tokens: ``dev:<sub>:<email>:<org>:<role>`` tokens (``settings.dev_auth_bypass=True``) for ordinary
members; RS256 tokens signed by a test key (JWKS patched) when the test needs ``product_admin``,
a fixed ``iat`` or no ``org_role``. Both go through the real ``get_claims``.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text

from app.api import deps
from app.core import db as core_db
from app.models.audit_log import AuditLog
from app.models.household import Household, HouseholdMember, MemberProjectAccess
from app.models.user import AppUser
from tests.integration.helpers import API, TEST_DB_URL, auth, dev, signed

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL, reason="set WW_TEST_DATABASE_URL to run integration tests"
)


async def _scalar(sessions, stmt):
    async with sessions() as s:
        return (await s.execute(stmt)).scalar()


async def _count(sessions, model, *where):
    return await _scalar(sessions, select(func.count()).select_from(model).where(*where))


async def _household(sessions, org) -> Household | None:
    async with sessions() as s:
        return (
            await s.execute(select(Household).where(Household.auth_org_id == org))
        ).scalar_one_or_none()


async def _member(sessions, org, sub) -> HouseholdMember | None:
    async with sessions() as s:
        return (
            await s.execute(
                select(HouseholdMember)
                .join(Household, Household.id == HouseholdMember.household_id)
                .join(AppUser, AppUser.id == HouseholdMember.user_id)
                .where(Household.auth_org_id == org, AppUser.auth_subject == sub)
            )
        ).scalar_one_or_none()


async def _exec(sessions, sql, params=None):
    async with sessions() as s, s.begin():
        await s.execute(text(sql), params or {})


async def _get(client, token, **headers):
    return await client.get(f"{API}/projects", headers=auth(token, **headers))


async def _post_project(client, token, name, **headers):
    return await client.post(f"{API}/projects", json={"name": name, "base_currency": "INR"}, headers=auth(token, **headers))


async def _give_currency(client, sessions, owner_token):
    """Setup: create the organisation and give it a currency, without audit rows."""
    assert (await client.get(f"{API}/me", headers=auth(owner_token))).status_code == 200
    await _exec(sessions, "UPDATE household SET base_currency = 'INR' WHERE base_currency IS NULL")


async def test_app_sessions_run_as_ww_app(env):
    _, _, app_sessions = env
    async with app_sessions() as s:
        assert (await s.execute(text("select current_user"))).scalar() == "ww_app"
        bypass = await s.execute(
            text("select rolbypassrls or rolsuper from pg_roles where rolname = current_user")
        )
        assert bypass.scalar() is False


async def test_owner_first_request_creates_household(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    r = await _get(client, dev("own1", org, "owner"))
    assert r.status_code == 200, r.text
    hh = await _household(sysdb, org)
    assert hh is not None
    assert hh.base_currency is None  # the owner picks it on first use
    owner_id = await _scalar(sysdb, select(AppUser.id).where(AppUser.auth_subject == "own1"))
    assert hh.owner_user_id == owner_id
    m = await _member(sysdb, org, "own1")
    assert m is not None and m.org_role == "owner" and m.role_id is None
    assert m.status.value == "active"
    # a second request reuses it
    assert (await _get(client, dev("own1", org, "owner"))).status_code == 200
    assert await _count(sysdb, Household, Household.auth_org_id == org) == 1


async def test_editor_joins_existing_org_without_project_access(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    assert (await _get(client, dev("own2", org, "owner"))).status_code == 200
    r = await _get(client, dev("ed2", org, "editor"))
    assert r.status_code == 200, r.text
    m = await _member(sysdb, org, "ed2")
    assert m is not None and m.org_role == "editor" and m.can_view_shadow is False
    assert m.status.value == "active" and m.relationship_type.value == "collaborator"
    assert await _count(sysdb, MemberProjectAccess, MemberProjectAccess.member_id == m.id) == 0
    # a role change in the token updates the row
    assert (await _get(client, dev("ed2", org, "viewer"))).status_code == 200
    assert (await _member(sysdb, org, "ed2")).org_role == "viewer"


async def test_editor_before_household_exists_gets_409(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    r = await _get(client, dev("ed3", org, "editor"))
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "organization not initialised yet - ask the owner to sign in first"
    )
    assert await _household(sysdb, org) is None


async def test_revocation_strictly_before_not_before(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    iat = int(time.time()) - 60
    tok = signed("own4", org_id=org, org_role="owner", permissions=["report.view"], iat=iat)
    assert (await _get(client, tok)).status_code == 200

    await _exec(
        sysdb,
        "INSERT INTO token_revocation (sub, org_id, not_before) VALUES (:s, :o, :nb)",
        {"s": "own4", "o": org, "nb": datetime.fromtimestamp(iat + 1, UTC)},
    )
    r = await _get(client, tok)
    assert r.status_code == 401 and r.json()["detail"] == "token revoked"

    await _exec(
        sysdb,
        "UPDATE token_revocation SET not_before = :nb WHERE sub = :s",
        {"s": "own4", "nb": datetime.fromtimestamp(iat, UTC)},
    )
    assert (await _get(client, tok)).status_code == 200


async def test_removed_member_revoked_or_roleless(env):
    """A removed member never gets 200/500: revocation -> 401 (and no row is recreated);
    a token without org_role -> 403."""
    client, sysdb, _ = env
    org = uuid.uuid4()
    assert (await _get(client, dev("own5", org, "owner"))).status_code == 200
    iat = int(time.time()) - 60
    ed = signed("ed5", org_id=org, org_role="editor", permissions=["report.view"], iat=iat)
    assert (await _get(client, ed)).status_code == 200

    # authYantra removes the member: the row goes and a revocation marker is written.
    member_id = (await _member(sysdb, org, "ed5")).id
    await _exec(sysdb, "DELETE FROM household_member WHERE id = :i", {"i": member_id})
    await _exec(
        sysdb,
        "INSERT INTO token_revocation (sub, org_id, not_before) VALUES (:s, :o, :nb)",
        {"s": "ed5", "o": org, "nb": datetime.fromtimestamp(iat + 30, UTC)},
    )
    r = await _get(client, ed)
    assert r.status_code == 401
    assert await _member(sysdb, org, "ed5") is None, "revoked token must not recreate membership"

    # A fresh token without org_role for this org is refused.
    roleless = signed("ed5", org_id=org, permissions=["report.view"])
    r = await _get(client, roleless)
    assert r.status_code == 403 and r.json()["detail"] == "not a member of this organization"
    assert await _member(sysdb, org, "ed5") is None


async def test_token_without_org_role_gets_403(env):
    client, _, _ = env
    org = uuid.uuid4()
    assert (await _get(client, dev("own6", org, "owner"))).status_code == 200
    r = await _get(client, signed("x6", org_id=org))
    assert r.status_code == 403


async def test_token_without_org_gets_400(env):
    client, _, _ = env
    r = await _get(client, signed("x7", org_role="owner"))
    assert r.status_code == 400 and r.json()["detail"] == "token has no organization"


async def test_concurrent_first_requests_create_one_household(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    tok = dev("own8", org, "owner")
    results = await asyncio.gather(*(_get(client, tok) for _ in range(3)))
    assert [r.status_code for r in results] == [200, 200, 200], [r.text for r in results]
    assert await _count(sysdb, Household, Household.auth_org_id == org) == 1
    assert await _count(sysdb, AppUser, AppUser.auth_subject == "own8") == 1
    assert await _scalar(
        sysdb,
        select(func.count())
        .select_from(HouseholdMember)
        .join(Household, Household.id == HouseholdMember.household_id)
        .where(Household.auth_org_id == org),
    ) == 1


async def test_concurrent_creators_race_on_unique_org(env, monkeypatch):
    """Force a real race: both requests pass the lookup (barrier) before either creates, so both
    INSERT the household; the loser blocks on the unique index, gets IntegrityError once the
    winner commits, rolls back its savepoint and re-selects. (The user must already exist, or
    the two requests serialize on the app_user insert before ever reaching the lookup.)"""
    client, sysdb, _ = env
    org = uuid.uuid4()
    other = uuid.uuid4()
    assert (await _get(client, dev("own13", other, "owner"))).status_code == 200

    real = deps.lookup_household
    barrier = asyncio.Barrier(2)
    calls = {"n": 0}

    async def synced(org_id):
        calls["n"] += 1
        result = await real(org_id)
        if calls["n"] <= 2:
            await asyncio.wait_for(barrier.wait(), timeout=10)
        return result

    monkeypatch.setattr(deps, "lookup_household", synced)
    tok = dev("own13", org, "owner")
    results = await asyncio.gather(_get(client, tok), _get(client, tok))
    assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
    assert calls["n"] == 3, "loser must re-select after the IntegrityError"
    assert await _count(sysdb, Household, Household.auth_org_id == org) == 1


async def test_create_race_falls_back_to_reselect(env, monkeypatch):
    """Deterministic version of the race: the first lookup misses a household that another
    request already committed, so creation hits the unique auth_org_id and must re-select."""
    client, sysdb, _ = env
    org = uuid.uuid4()
    tok = dev("own9", org, "owner")
    assert (await _get(client, tok)).status_code == 200

    real = deps.lookup_household
    calls = {"n": 0}

    async def stale_first(org_id):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return await real(org_id)

    monkeypatch.setattr(deps, "lookup_household", stale_first)
    r = await _get(client, tok)
    assert r.status_code == 200, r.text
    assert calls["n"] == 2
    assert await _count(sysdb, Household, Household.auth_org_id == org) == 1


async def test_x_household_id_header_is_ignored(env):
    client, sysdb, _ = env
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    a, b = dev("ownA", org_a, "owner"), dev("ownB", org_b, "owner")
    for token in (a, b):
        await _give_currency(client, sysdb, token)
    r = await _post_project(client, a, "A secret")
    assert r.status_code == 201, r.text
    assert (await _get(client, b)).status_code == 200
    hh_a = await _household(sysdb, org_a)
    hh_b = await _household(sysdb, org_b)

    r = await _get(client, b, **{"X-Household-Id": str(hh_a.id)})
    assert r.status_code == 200
    assert r.json() == []
    r = await client.get(
        f"{API}/households", headers=auth(b, **{"X-Household-Id": str(hh_a.id)})
    )
    assert [h["id"] for h in r.json()] == [str(hh_b.id)]


async def test_product_admin_act_as_is_audited(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    await _give_currency(client, sysdb, dev("own10", org, "owner"))
    assert (await _post_project(client, dev("own10", org, "owner"), "Theirs")).status_code == 201
    hh = await _household(sysdb, org)

    admin = signed("padmin", org_id=uuid.uuid4(), product_admin=True)
    r = await _get(client, admin, **{"X-Act-As-Org": str(org)})
    assert r.status_code == 200, r.text
    assert [p["name"] for p in r.json()] == ["Theirs"]

    async with sysdb() as s:
        rows = (await s.execute(select(AuditLog))).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert (
        row.household_id, row.actor_sub, row.action, row.method, row.path, row.target_org_id
    ) == (hh.id, "padmin", "act_as", "GET", f"{API}/projects", org)
    assert await _member(sysdb, org, "padmin") is None

    # support can look, never change; the refused attempt is still audited
    r = await _post_project(client, admin, "by admin", **{"X-Act-As-Org": str(org)})
    assert r.status_code == 403 and r.json()["detail"] == "Support access is read-only", r.text
    assert await _count(sysdb, AuditLog) == 2
    assert await _member(sysdb, org, "padmin") is None


async def test_product_admin_failed_request_is_still_audited(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    assert (await _get(client, dev("own14", org, "owner"))).status_code == 200
    admin = signed("padmin4", org_id=uuid.uuid4(), product_admin=True)
    hdr = {"X-Act-As-Org": str(org)}

    r = await client.get(f"{API}/transactions/{uuid.uuid4()}", headers=auth(admin, **hdr))
    assert r.status_code == 404
    assert await _count(sysdb, AuditLog) == 1

    r = await client.patch(
        f"{API}/projects/{uuid.uuid4()}", json={"name": "x"}, headers=auth(admin, **hdr)
    )
    assert r.status_code == 403
    async with sysdb() as s:
        rows = (await s.execute(select(AuditLog).order_by(AuditLog.created_at))).scalars().all()
    assert len(rows) == 2
    assert {(row.method, row.actor_sub, row.target_org_id) for row in rows} == {
        ("GET", "padmin4", org),
        ("PATCH", "padmin4", org),
    }


async def test_product_admin_revoked_in_home_org_cannot_act_as(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    home = uuid.uuid4()
    assert (await _get(client, dev("own15", org, "owner"))).status_code == 200
    iat = int(time.time()) - 60
    admin = signed("padmin5", org_id=home, product_admin=True, iat=iat)
    hdr = {"X-Act-As-Org": str(org)}
    assert (await _get(client, admin, **hdr)).status_code == 200

    await _exec(
        sysdb,
        "INSERT INTO token_revocation (sub, org_id, not_before) VALUES (:s, :o, :nb)",
        {"s": "padmin5", "o": home, "nb": datetime.fromtimestamp(iat + 1, UTC)},
    )
    r = await _get(client, admin, **hdr)
    assert r.status_code == 401 and r.json()["detail"] == "token revoked"
    assert await _count(sysdb, AuditLog) == 1  # the revoked attempt wrote nothing


async def test_product_admin_act_as_unknown_org_404(env):
    client, sysdb, _ = env
    admin = signed("padmin2", product_admin=True)
    unknown = uuid.uuid4()
    r = await _get(client, admin, **{"X-Act-As-Org": str(unknown)})
    assert r.status_code == 404 and r.json()["detail"] == "organization not found"
    assert await _household(sysdb, unknown) is None
    assert await _count(sysdb, AuditLog) == 0


async def test_product_admin_malformed_act_as_400(env):
    client, _, _ = env
    admin = signed("padmin3", product_admin=True)
    r = await _get(client, admin, **{"X-Act-As-Org": "not-a-uuid"})
    assert r.status_code == 400


async def test_non_admin_act_as_header_is_ignored(env):
    client, sysdb, _ = env
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    await _give_currency(client, sysdb, dev("ownC", org_a, "owner"))
    assert (await _post_project(client, dev("ownC", org_a, "owner"), "A only")).status_code == 201
    r = await _get(client, dev("ownD", org_b, "owner"), **{"X-Act-As-Org": str(org_a)})
    assert r.status_code == 200 and r.json() == []
    assert await _count(sysdb, AuditLog) == 0


async def test_project_manage_requires_permission(env):
    client, sysdb, _ = env
    org = uuid.uuid4()
    await _give_currency(client, sysdb, dev("own11", org, "owner"))
    r = await _post_project(client, dev("own11", org, "owner"), "P")
    assert r.status_code == 201
    r = await _post_project(client, dev("ed11", org, "editor"), "Q")
    assert r.status_code == 403
    assert r.json()["detail"] == "missing permission: project.manage"


async def test_post_households_is_gone(env):
    client, _, _ = env
    r = await client.post(
        f"{API}/households",
        json={"name": "x", "base_currency": "INR"},
        headers=auth(dev("own12", uuid.uuid4(), "owner")),
    )
    assert r.status_code == 410
    assert r.json()["detail"] == "organizations are created in authYantra"


async def test_system_session_refuses_rls_bound_role(env, monkeypatch):
    """A system connection subject to RLS would see no households; refuse it loudly."""
    _, _, app_sessions = env
    monkeypatch.setattr(core_db, "SystemSessionFactory", app_sessions)  # ww_app: NOBYPASSRLS
    monkeypatch.setattr(core_db, "_system_role_verified", False)
    with pytest.raises(RuntimeError, match="BYPASSRLS"):
        async with core_db.system_session():
            pass
