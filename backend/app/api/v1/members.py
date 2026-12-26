"""Members page: the authYantra org roster plus CountPanda's per-member project/shadow grants.

Org membership and roles are owned by authYantra (managed via ``manage_url``). CountPanda stores only
which projects a member may access (``member_project_access``) and whether they see shadow amounts
(``household_member.can_view_shadow`` plus a per-project override).
"""

from __future__ import annotations

import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import selectinload

from app.services import rate_limit
from app.api.deps import RequestContext, get_bearer, require_permission
from app.core.config import settings
from app.models.enums import MemberStatus, ProjectAccessLevel
from app.models.household import HouseholdMember, MemberProjectAccess
from app.models.member_invite import MemberInviteAccess
from app.models.project import Project
from app.models.user import AppUser
from app.schemas.member import (
    MemberAccessUpdate,
    MemberInvite,
    MemberRead,
    ProjectAccessInput,
    ProjectAccessRead,
    RoleChoice,
)
from app.services.authyantra_client import (
    AuthYantraClient,
    AuthYantraError,
    AuthYantraRefused,
    AuthYantraUnavailable,
    get_authyantra_client,
    invite_member,
    role_catalogs,
)

router = APIRouter(tags=["members"])

IDP_UNAVAILABLE = "identity provider unavailable"


def _manage_url(org_id: uuid.UUID | None) -> str:
    return_to = quote(settings.frontend_base_url + "/members", safe="")
    return f"{settings.authyantra_console_url}/organizations/{org_id}?return_to={return_to}"


def _grants(member: HouseholdMember | None) -> tuple[bool, list[ProjectAccessRead]]:
    if member is None:
        return False, []
    access = sorted(member.project_access, key=lambda a: str(a.project_id))
    return member.can_view_shadow, [
        ProjectAccessRead(
            project_id=a.project_id,
            access_level=a.access_level,
            can_view_shadow=a.can_view_shadow,
        )
        for a in access
    ]


async def _local_members(
    ctx: RequestContext, sub: str | None = None
) -> list[tuple[HouseholdMember, AppUser]]:
    stmt = (
        select(HouseholdMember, AppUser)
        .join(AppUser, AppUser.id == HouseholdMember.user_id)
        .where(HouseholdMember.household_id == ctx.household_id)
        .options(selectinload(HouseholdMember.project_access))
        .execution_options(populate_existing=True)
    )
    if sub is not None:
        stmt = stmt.where(AppUser.auth_subject == sub)
    return [(m, u) for m, u in (await ctx.db.execute(stmt)).all()]


async def _pending_rows(ctx: RequestContext) -> list[MemberInviteAccess]:
    return list(
        (
            await ctx.db.execute(
                select(MemberInviteAccess).where(MemberInviteAccess.household_id == ctx.household_id)
            )
        ).scalars()
    )


def _pending_grants(p: MemberInviteAccess) -> tuple[bool, list[ProjectAccessRead]]:
    return p.can_view_shadow, [
        ProjectAccessRead(project_id=uuid.UUID(g["project_id"]), access_level=g["access_level"], can_view_shadow=None)
        for g in sorted(p.project_access or [], key=lambda g: g["project_id"])
    ]


async def _check_projects(ctx: RequestContext, grants: list[ProjectAccessInput]) -> None:
    project_ids = [g.project_id for g in grants]
    if len(set(project_ids)) != len(project_ids):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="duplicate project_id")
    if not project_ids:
        return
    owned = set(
        (
            await ctx.db.execute(
                select(Project.id).where(
                    Project.id.in_(project_ids),
                    Project.household_id == ctx.household_id,
                    Project.deleted_at.is_(None),
                )
            )
        ).scalars()
    )
    unknown = set(project_ids) - owned
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unknown project ids: {sorted(str(p) for p in unknown)}",
        )


async def _save_pending(
    ctx: RequestContext, email: str, grants: list[ProjectAccessInput] | None, can_view_shadow: bool | None
) -> MemberInviteAccess:
    """Merge access for someone who has not opened CountPanda yet into their stored row."""
    row = (
        await ctx.db.execute(
            select(MemberInviteAccess).where(
                MemberInviteAccess.household_id == ctx.household_id, MemberInviteAccess.email == email
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = MemberInviteAccess(household_id=ctx.household_id, email=email, project_access=[], can_view_shadow=False)
        ctx.db.add(row)
    current = {g["project_id"]: g for g in (row.project_access or [])}
    for g in grants or []:
        if g.access_level is ProjectAccessLevel.none:
            current.pop(str(g.project_id), None)
        else:
            current[str(g.project_id)] = {"project_id": str(g.project_id), "access_level": g.access_level.value}
    row.project_access = sorted(current.values(), key=lambda g: g["project_id"])
    if can_view_shadow is not None:
        row.can_view_shadow = can_view_shadow
    await ctx.db.flush()
    return row


def _idp_error(exc: Exception) -> HTTPException:
    if isinstance(exc, AuthYantraRefused):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.detail)
    if isinstance(exc, AuthYantraError) and exc.status_code == status.HTTP_403_FORBIDDEN:
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="authYantra refused (org admin required)")
    if isinstance(exc, AuthYantraError):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="identity provider rejected the token")
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=IDP_UNAVAILABLE)


@router.get("/members/roles", response_model=list[RoleChoice])
async def member_roles(
    bearer: str = Depends(get_bearer),
    ctx: RequestContext = Depends(require_permission("member.manage")),
    ay: AuthYantraClient = Depends(get_authyantra_client),
) -> list[RoleChoice]:
    """Roles an invite can give: this org's CountPanda role catalog in authYantra (never owner)."""
    try:
        catalogs = await role_catalogs(ay, ctx.org_id, bearer)
    except (AuthYantraError, AuthYantraRefused, AuthYantraUnavailable) as exc:
        raise _idp_error(exc) from exc
    mine = next(
        (c for c in catalogs if c.get("app_id") and any(r.get("role") == "member" for r in c.get("roles", []))),
        catalogs[0] if catalogs else None,
    )
    roles = (mine or {}).get("roles", [])
    return [RoleChoice(role=r["role"], builtin=bool(r.get("builtin"))) for r in roles if r.get("role") != "owner"]


@router.post("/members/invite", status_code=status.HTTP_201_CREATED)
async def invite(
    payload: MemberInvite,
    bearer: str = Depends(get_bearer),
    ctx: RequestContext = Depends(require_permission("member.manage")),
    ay: AuthYantraClient = Depends(get_authyantra_client),
) -> dict:
    """Invite by email through authYantra and keep the chosen access until their first visit."""
    if payload.role == "owner":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="an invitation cannot make someone an owner")
    rate_limit.hit("invite", ctx.household_id)
    await _check_projects(ctx, payload.project_access)
    try:
        sent = await invite_member(ay, ctx.org_id, bearer, payload.email, payload.role)
    except (AuthYantraError, AuthYantraRefused, AuthYantraUnavailable) as exc:
        raise _idp_error(exc) from exc
    await _save_pending(ctx, payload.email, payload.project_access, payload.can_view_shadow)
    return {"invited_email": sent.get("invited_email", payload.email), "invite_type": sent.get("invite_type")}


@router.get("/members", response_model=list[MemberRead])
async def list_members(
    bearer: str = Depends(get_bearer),
    ctx: RequestContext = Depends(require_permission("member.manage")),
    ay: AuthYantraClient = Depends(get_authyantra_client),
) -> list[MemberRead]:
    """One entry per authYantra org member (active and inactive), joined to local grants."""
    try:
        roster = await ay.list_org_members(ctx.org_id, bearer)
    except AuthYantraError as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="authYantra refused the org roster (org admin required)",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="identity provider rejected the token",
        ) from exc
    except AuthYantraUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=IDP_UNAVAILABLE
        ) from exc

    local = {u.auth_subject: m for m, u in await _local_members(ctx)}
    pending = {p.email: p for p in await _pending_rows(ctx)}
    manage_url = _manage_url(ctx.org_id)
    out: list[MemberRead] = []
    for entry in roster:
        sub = entry.get("user_id")
        if sub is None:
            continue
        sub = str(sub)
        member = local.get(sub)
        can_view_shadow, project_access = _grants(member)
        email = (entry.get("email") or "").lower()
        if member is None and email in pending:
            can_view_shadow, project_access = _pending_grants(pending[email])
        out.append(
            MemberRead(
                sub=sub,
                email=entry.get("email"),
                display_name=entry.get("display_name"),
                org_role=entry.get("role"),
                is_active=bool(entry.get("is_active", True)),
                has_signed_in=member is not None,
                can_view_shadow=can_view_shadow,
                project_access=project_access,
                manage_url=manage_url,
            )
        )
    return out


@router.patch("/members/{sub}/access", response_model=MemberRead)
async def update_member_access(
    sub: str,
    payload: MemberAccessUpdate,
    bearer: str = Depends(get_bearer),
    ctx: RequestContext = Depends(require_permission("member.manage")),
    ay: AuthYantraClient = Depends(get_authyantra_client),
) -> MemberRead:
    """Set a member's shadow flag and/or per-project grants (listed projects only)."""
    if sub == ctx.user.auth_subject:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="cannot change your own access",
        )
    found = await _local_members(ctx, sub)
    if not found:
        # not opened CountPanda yet: keep the access for their first visit (authYantra says who they are)
        try:
            roster = await ay.list_org_members(ctx.org_id, bearer)
        except (AuthYantraError, AuthYantraUnavailable) as exc:
            raise _idp_error(exc) from exc
        entry = next((e for e in roster if str(e.get("user_id")) == sub), None)
        if entry is None or not entry.get("email"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="not a member of this organization")
        if entry.get("role") == "owner":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="an owner's access cannot be changed")
        await _check_projects(ctx, payload.project_access or [])
        row = await _save_pending(ctx, entry["email"].lower(), payload.project_access, payload.can_view_shadow)
        can_view_shadow, project_access = _pending_grants(row)
        return MemberRead(
            sub=sub, email=entry.get("email"), display_name=entry.get("display_name"),
            org_role=entry.get("role"), is_active=bool(entry.get("is_active", True)), has_signed_in=False,
            can_view_shadow=can_view_shadow, project_access=project_access, manage_url=_manage_url(ctx.org_id),
        )
    member, _user = found[0]
    if member.org_role == "owner":
        # Owners always see everything (owner implies can_view_shadow, R34).
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="an owner's access cannot be changed",
        )

    grants = payload.project_access or []
    await _check_projects(ctx, grants)

    if payload.can_view_shadow is not None:
        member.can_view_shadow = payload.can_view_shadow
        await ctx.db.flush()

    for grant in grants:
        if grant.access_level is ProjectAccessLevel.none and grant.can_view_shadow is None:
            await ctx.db.execute(
                delete(MemberProjectAccess).where(
                    MemberProjectAccess.member_id == member.id,
                    MemberProjectAccess.project_id == grant.project_id,
                )
            )
            continue
        stmt = pg_insert(MemberProjectAccess).values(
            id=uuid.uuid4(),
            member_id=member.id,
            project_id=grant.project_id,
            access_level=grant.access_level,
            can_view_shadow=grant.can_view_shadow,
        )
        await ctx.db.execute(
            stmt.on_conflict_do_update(
                index_elements=["member_id", "project_id"],
                set_={
                    "access_level": stmt.excluded.access_level,
                    "can_view_shadow": stmt.excluded.can_view_shadow,
                    "updated_at": func.now(),
                },
            )
        )

    member, user = (await _local_members(ctx, sub))[0]
    can_view_shadow, project_access = _grants(member)
    return MemberRead(
        sub=sub,
        email=user.email,
        display_name=user.display_name,
        org_role=member.org_role,
        is_active=member.status is MemberStatus.active,
        has_signed_in=True,
        can_view_shadow=can_view_shadow,
        project_access=project_access,
        manage_url=_manage_url(ctx.org_id),
    )
