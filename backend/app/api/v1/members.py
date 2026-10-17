"""Members page: the authYantra org roster plus WorthWise's per-member project/shadow grants.

Org membership and roles are owned by authYantra (managed via ``manage_url``). WorthWise stores only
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

from app.api.deps import RequestContext, get_bearer, require_permission
from app.core.config import settings
from app.models.enums import MemberStatus, ProjectAccessLevel
from app.models.household import HouseholdMember, MemberProjectAccess
from app.models.project import Project
from app.models.user import AppUser
from app.schemas.member import MemberAccessUpdate, MemberRead, ProjectAccessRead
from app.services.authyantra_client import (
    AuthYantraClient,
    AuthYantraError,
    AuthYantraUnavailable,
    get_authyantra_client,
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
    manage_url = _manage_url(ctx.org_id)
    out: list[MemberRead] = []
    for entry in roster:
        sub = entry.get("user_id")
        if sub is None:
            continue
        sub = str(sub)
        member = local.get(sub)
        can_view_shadow, project_access = _grants(member)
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
    ctx: RequestContext = Depends(require_permission("member.manage")),
) -> MemberRead:
    """Set a member's shadow flag and/or per-project grants (listed projects only)."""
    if sub == ctx.user.auth_subject:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="cannot change your own access",
        )
    found = await _local_members(ctx, sub)
    if not found:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="member has not signed in to WorthWise yet",
        )
    member, _user = found[0]
    if member.org_role == "owner":
        # Owners always see everything (owner implies can_view_shadow, R34).
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="an owner's access cannot be changed",
        )

    grants = payload.project_access or []
    project_ids = [g.project_id for g in grants]
    if len(set(project_ids)) != len(project_ids):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="duplicate project_id")
    if project_ids:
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
