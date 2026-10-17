"""FastAPI dependencies: token auth, JIT user, active household, RLS session, permission checks.

Request flow:

1. Verify the bearer access token against authYantra's JWKS (``get_claims``).
2. Open a DB transaction and JIT-provision the local ``app_user`` (``app_user`` is global, not
   household-scoped, so this happens before RLS context is applied).
3. Resolve the **active household** from the ``X-Household-Id`` header or the user's default, load
   the caller's membership, and apply the Postgres RLS GUCs for the rest of the request.
4. Hand a ``RequestContext`` to the route.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import SessionFactory, set_rls_context
from app.core.security import TokenClaims, TokenError, verify_access_token
from app.models.household import HouseholdMember
from app.models.user import AppUser
from app.services.provisioning import get_or_create_user


def get_claims(authorization: str | None = Header(default=None)) -> TokenClaims:
    """Extract and verify the bearer access token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        return verify_access_token(token)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@dataclass
class RequestContext:
    db: AsyncSession
    user: AppUser
    member: HouseholdMember | None
    household_id: uuid.UUID | None

    def has_permission(self, permission: str) -> bool:
        if self.member is None or self.member.role is None:
            return False
        return permission in (self.member.role.permissions or [])

    def can_view_shadow(self, project_id: uuid.UUID | None = None) -> bool:
        """Effective shadow visibility = role permission AND member/project flag."""
        if self.member is None:
            return False
        if not self.has_permission("transaction.view_shadow"):
            return False
        # Per-project override takes precedence over the household-wide default.
        if project_id is not None:
            for access in self.member.project_access:
                if access.project_id == project_id and access.can_view_shadow is not None:
                    return access.can_view_shadow
        return self.member.can_view_shadow


async def get_context(
    claims: TokenClaims = Depends(get_claims),
    x_household_id: str | None = Header(default=None),
) -> AsyncIterator[RequestContext]:
    """Yield a per-request context with an RLS-scoped session."""
    async with SessionFactory() as session:
        async with session.begin():
            user = await get_or_create_user(session, claims)

            household_id = _resolve_household_id(x_household_id, user)

            # Apply the RLS context BEFORE loading membership. The household_member
            # policy exposes a member row via ``user_id = app_current_user()``, so the
            # GUCs must already be set — otherwise, under a non-superuser app role, the
            # membership lookup sees nothing and every household request 403s.
            await set_rls_context(
                session,
                household_id=str(household_id) if household_id else None,
                user_id=str(user.id),
            )

            member: HouseholdMember | None = None
            if household_id is not None:
                member = await _load_member(session, household_id, user.id)
                if member is None:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="not a member of the requested household",
                    )

            yield RequestContext(
                db=session,
                user=user,
                member=member,
                household_id=household_id,
            )


def _resolve_household_id(header_value: str | None, user: AppUser) -> uuid.UUID | None:
    if header_value:
        try:
            return uuid.UUID(header_value)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="invalid X-Household-Id",
            ) from exc
    return user.default_household_id


async def _load_member(
    session: AsyncSession,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
) -> HouseholdMember | None:
    result = await session.execute(
        select(HouseholdMember)
        .where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
        .options(
            selectinload(HouseholdMember.role),
            selectinload(HouseholdMember.project_access),
        )
    )
    return result.scalar_one_or_none()


def require_permission(permission: str):
    """Dependency factory enforcing a role permission on the active household."""

    async def _checker(ctx: RequestContext = Depends(get_context)) -> RequestContext:
        if not ctx.has_permission(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"missing permission: {permission}",
            )
        return ctx

    return _checker


def require_household(ctx: RequestContext = Depends(get_context)) -> RequestContext:
    """Ensure an active household is selected for the request."""
    if ctx.household_id is None or ctx.member is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="no active household; create one or pass X-Household-Id",
        )
    return ctx
