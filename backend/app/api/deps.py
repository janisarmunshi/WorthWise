"""FastAPI dependencies: token auth, JIT user, tenant from the token, RLS session, permissions.

Request flow (``get_context``):

1. Verify the bearer access token against authYantra's JWKS (``get_claims``).
2. Pick the target organization: ``X-Act-As-Org`` for a product admin (audited), otherwise the
   token's ``org_id``. ``X-Household-Id`` is no longer read; the tenant comes only from the token.
3. Refuse revoked tokens (``token_revocation``), then tokens with no org role for the org.
4. JIT-provision the local ``app_user``; find the household bound to the org (system lookup,
   bypassing RLS) or, for the org's owner on their first request, create it. A household whose
   org was deleted (``is_active`` false) is refused with 403, except to an acting-as product admin.
5. Apply the Postgres RLS GUCs for that household, upsert the caller's membership from the token
   (or write an ``audit_log`` row when acting-as), and hand a ``RequestContext`` to the route.

Permissions are the token's ``permissions`` claim; the local ``role`` table is no longer used.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field
from datetime import UTC

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import SessionFactory, set_rls_context, system_session
from app.core.security import TokenClaims, TokenError, verify_access_token
from app.models.account import Account
from app.models.audit_log import AuditLog
from app.models.enums import MemberRelationship, MemberStatus, ProjectAccessLevel
from app.models.household import Household, HouseholdMember, MemberProjectAccess
from app.models.member_invite import MemberInviteAccess
from app.models.nominee import Nominee, NomineeProject
from app.models.project import Project
from app.models.token_revocation import ORG_WIDE_SUB, USER_WIDE_ORG, TokenRevocation
from app.models.user import AppUser
from app.services.balances import BalanceView
from app.services.hidden_amounts import KEY_INFO, attach_key
from app.services.provisioning import create_household, get_or_create_user

log = logging.getLogger(__name__)

ACT_AS_HEADER = "X-Act-As-Org"
# support (acting-as through the header) may only read
SUPPORT_METHODS = frozenset({"GET", "HEAD"})
SUPPORT_READ_ONLY = "Support access is read-only"

# Org roles that see (and may write to) every project regardless of ``member_project_access``.
ALL_PROJECTS_ROLES = frozenset({"owner", "admin"})

NOMINEE_HEADER = "X-Nominee-For"
NO_NOMINEE_ACCESS = "no nominee access to this organization"
# what an open nominee may do: read everything, full amounts, open vault items; never change anything
NOMINEE_PERMISSIONS = frozenset({"report.view", "vault.read", "transaction.view_shadow"})

# Ordering of per-project access levels (``none`` grants nothing).
_ACCESS_RANK = {
    ProjectAccessLevel.none: 0,
    ProjectAccessLevel.viewer: 1,
    ProjectAccessLevel.editor: 2,
    ProjectAccessLevel.manager: 3,
}


def get_bearer(authorization: str | None = Header(default=None)) -> str:
    """The raw bearer token from the ``Authorization`` header (401 if absent)."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return authorization.split(" ", 1)[1].strip()


def get_claims(token: str = Depends(get_bearer)) -> TokenClaims:
    """Extract and verify the bearer access token."""
    try:
        return verify_access_token(token)
    except TokenError as exc:
        log.info("token refused: %s", exc)  # the reason stays in the log, never in the reply
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sign in again",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


@dataclass
class RequestContext:
    db: AsyncSession
    user: AppUser
    member: HouseholdMember | None
    household_id: uuid.UUID | None
    permissions: frozenset[str] = field(default_factory=frozenset)
    # True when a product admin is acting-as an organization via ``X-Act-As-Org``.
    acting_as: bool = False
    # True for support: acting-as through the header (read-only). The recurring worker acts-as
    # with no request and keeps full rights.
    support: bool = False
    # The authYantra organization the request is scoped to (the household's ``auth_org_id``).
    org_id: uuid.UUID | None = None
    # The HTTP request, so ledger audit rows can record method/path in the request's own session.
    request: Request | None = None
    # True when an open nominee reads this organization (``X-Nominee-For``): read-only.
    nominee: bool = False
    # A nominee's live projects; ``None`` = all projects (meaningful only when ``nominee``).
    nominee_project_ids: frozenset[uuid.UUID] | None = None
    # When the person last typed their password (``auth_time``, epoch seconds), if the token says.
    auth_time: int | None = None

    def has_permission(self, permission: str) -> bool:
        return self.acting_as or permission in self.permissions

    @property
    def _project_nominee(self) -> bool:
        """An open nominee named for chosen projects only."""
        return self.nominee and self.nominee_project_ids is not None

    @property
    def sees_all_projects(self) -> bool:
        """Owners/admins, acting-as product admins and all-projects nominees skip project grants."""
        if self.acting_as or (self.nominee and not self._project_nominee):
            return True
        return self.member is not None and self.member.org_role in ALL_PROJECTS_ROLES

    def shown_code(self, code: str) -> str:
        """An account code, or "" for people who can't open every project.

        Codes are numbered in order across the whole household, so a gap in the numbers someone
        can see would tell them an account exists in a project they can't open.
        """
        return code if self.sees_all_projects else ""

    @property
    def sees_org_wide(self) -> bool:
        """Items with no project (vault, instruments, budgets, templates); not project nominees'."""
        return not self._project_nominee

    def accessible_project_ids(
        self, min_level: ProjectAccessLevel | None = None
    ) -> set[uuid.UUID] | None:
        """Projects the caller may access at ``min_level`` or above; ``None`` means all.

        With no ``min_level``, any grant above ``none`` counts (i.e. at least ``viewer``).
        """
        if self.sees_all_projects:
            return None
        if self._project_nominee:
            # a project nominee reads (viewer level) and never more
            above_viewer = min_level is not None and _ACCESS_RANK[min_level] > 1
            return set() if above_viewer else set(self.nominee_project_ids)
        if self.member is None:
            return set()
        floor = _ACCESS_RANK[min_level] if min_level is not None else 1
        floor = max(floor, 1)
        return {
            access.project_id
            for access in self.member.project_access
            if _ACCESS_RANK[access.access_level] >= floor
        }

    def can_access_project(
        self, project_id: uuid.UUID, min_level: ProjectAccessLevel | None = None
    ) -> bool:
        ids = self.accessible_project_ids(min_level)
        return ids is None or project_id in ids

    def require_project_write(self, project_id: uuid.UUID) -> None:
        """403 unless the caller is owner/admin or holds ``editor``/``manager`` on the project."""
        if not self.can_access_project(project_id, ProjectAccessLevel.editor):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="no write access to this project",
            )

    async def require_entry_rights(
        self, project_id: uuid.UUID, account_ids: Iterable[uuid.UUID]
    ) -> None:
        """Who may create, change or void an entry on ``project_id`` touching ``account_ids``.

        ``transaction.create``: write access to the project, as before. Only
        ``transaction.journal`` (auditors): read access to the project and no cash or bank line,
        i.e. journal entries (JVs) only.
        """
        if self.has_permission("transaction.create"):
            self.require_project_write(project_id)
            return
        if not self.has_permission("transaction.journal"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="missing permission: transaction.create"
            )
        if not self.can_access_project(project_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="no access to this project"
            )
        if set(account_ids) & await self.cash_account_ids():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="you can post journal entries only: remove the cash, bank or card line",
            )

    async def cash_account_ids(self) -> set[uuid.UUID]:
        """Payment accounts: those flagged cash, bank or card, and everything under them."""
        rows = (
            await self.db.execute(
                select(Account.id, Account.parent_account_id, Account.is_cash).where(
                    Account.household_id == self.household_id
                )
            )
        ).all()
        children: dict[uuid.UUID, list[uuid.UUID]] = {}
        for acc_id, parent, _ in rows:
            if parent is not None:
                children.setdefault(parent, []).append(acc_id)
        out: set[uuid.UUID] = set()
        stack = [acc_id for acc_id, _, is_cash in rows if is_cash]
        while stack:
            current = stack.pop()
            if current not in out:
                out.add(current)
                stack.extend(children.get(current, []))
        return out

    def can_view_shadow(self, project_id: uuid.UUID | None = None) -> bool:
        """Effective shadow visibility = token permission AND member/project flag."""
        if self._project_nominee:
            # full amounts in their own projects only; with no project, fail closed
            return project_id is not None and project_id in self.nominee_project_ids
        if self.acting_as or self.nominee:
            return True
        if self.member is None:
            return False
        if not self.has_permission("transaction.view_shadow"):
            return False
        if self.member.org_role == "owner":
            # owners always see everything; an old per-project row from an earlier role is ignored
            return True
        # Per-project override takes precedence over the household-wide default.
        if project_id is not None:
            for access in self.member.project_access:
                if access.project_id == project_id and access.can_view_shadow is not None:
                    return access.can_view_shadow
        return self.member.can_view_shadow

    async def balance_view(self) -> BalanceView:
        """The projects and amount precision this caller may see in balances."""
        project_ids = self.accessible_project_ids()
        if project_ids is None and self._shadow_everywhere():
            return BalanceView(None, None)
        stmt = select(Project.id).where(Project.household_id == self.household_id)
        if project_ids is not None:
            stmt = stmt.where(Project.id.in_(project_ids))
        visible = (await self.db.execute(stmt)).scalars().all()
        return BalanceView(
            project_ids=frozenset(visible),
            full_amount_project_ids=frozenset(p for p in visible if self.can_view_shadow(p)),
        )

    def sees_item_in(self, project_id: uuid.UUID) -> bool:
        """Who sees a money-lent record: access to its project, and either the right to enter
        entries or full amounts there. The digest asks the same question (``services.reminders``)."""
        if not self.can_access_project(project_id):
            return False
        return self.has_permission("transaction.create") or self.sees_full_amounts(project_id)

    def sees_full_amounts(self, project_id: uuid.UUID | None) -> bool:
        """Full (shadow) amounts on ``project_id``; with ``None``, on every project."""
        if project_id is None:
            # full amounts in the projects they can open are not full amounts in all of them
            return self.sees_all_projects and self._shadow_everywhere()
        return self.can_view_shadow(project_id)

    def _shadow_everywhere(self) -> bool:
        """True when the caller sees full amounts in every project, including future ones."""
        if self._project_nominee:
            return False
        if self.acting_as or self.nominee:
            return True
        if self.member is None or not self.can_view_shadow():
            return False
        if self.member.org_role == "owner":
            return True
        return all(a.can_view_shadow is not False for a in self.member.project_access)


@dataclass(frozen=True)
class HouseholdRef:
    id: uuid.UUID
    owner_user_id: uuid.UUID
    is_active: bool = True


async def get_context(
    request: Request,
    claims: TokenClaims = Depends(get_claims),
) -> AsyncIterator[RequestContext]:
    """Yield a per-request context, scoped to the token's organization, with an RLS session."""
    target_org, acting_as, as_nominee = _resolve_target_org(request, claims)

    async with SessionFactory() as session:
        async with session.begin():
            # Revocation first: a revoked token must never (re)create a membership row.
            await _check_revocation(session, claims, target_org, acting_as=acting_as or as_nominee)
            if not acting_as and not as_nominee and claims.org_role is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="not a member of this organization",
                )

            user = await get_or_create_user(session, claims)
            user_id = user.id
            await _stamp_last_seen(session, user)
            await set_rls_context(session, household_id=None, user_id=str(user_id))

            household = await lookup_household(target_org)
            if as_nominee and (household is None or not household.is_active):
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NO_NOMINEE_ACCESS)
            if household is None:
                if acting_as:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="organization not found",
                    )
                household_id = await _create_household_for_org(session, user, claims, target_org)
            else:
                if not household.is_active and not acting_as:
                    # The org was deleted in authYantra (``org.deleted`` webhook). A product admin
                    # acting-as may still enter, for support and data recovery (audited below).
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="organization is inactive",
                    )
                household_id = household.id

            await set_rls_context(session, household_id=str(household_id), user_id=str(user_id))
            await attach_line_key(session, household_id)

            member: HouseholdMember | None = None
            if as_nominee:
                opened = (
                    await session.execute(
                        select(Nominee.id, Nominee.all_projects).where(
                            Nominee.household_id == household_id,
                            Nominee.nominee_user_id == user_id,
                            Nominee.status == "open",
                        )
                    )
                ).first()
                if opened is None:
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=NO_NOMINEE_ACCESS)
                # Row-level security shows an organization only to its members; a nominee reads it with
                # the owner's visibility. Changes stay refused by NOMINEE_PERMISSIONS, reads are limited
                # to the nominee's projects below, and audit rows still name the nominee (ctx.user).
                assert household is not None
                await set_rls_context(
                    session, household_id=str(household_id), user_id=str(household.owner_user_id)
                )
                nominee_project_ids = None
                if not opened.all_projects:
                    # only live projects: a deleted project grants nothing, and none left means none
                    nominee_project_ids = frozenset(
                        (
                            await session.execute(
                                select(NomineeProject.project_id)
                                .join(Project, Project.id == NomineeProject.project_id)
                                .where(
                                    NomineeProject.nominee_id == opened.id,
                                    Project.deleted_at.is_(None),
                                )
                            )
                        ).scalars()
                    )
                yield RequestContext(
                    db=session, user=user, member=None, household_id=household_id,
                    permissions=NOMINEE_PERMISSIONS, org_id=target_org, request=request, nominee=True,
                    nominee_project_ids=nominee_project_ids, auth_time=_auth_time(claims),
                )
                return
            if acting_as:
                # Committed in its own transaction BEFORE the route runs, so a request that
                # later fails (and rolls this one back) is still audited.
                await _write_act_as_audit(request, claims, household_id, user_id, target_org)
                if request.method not in SUPPORT_METHODS:
                    # support can look, never change: refused here, after the attempt is audited
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=SUPPORT_READ_ONLY)
            else:
                assert claims.org_role is not None
                member = await _upsert_member(session, household_id, user_id, claims.org_role, claims.permissions)

            yield RequestContext(
                db=session,
                user=user,
                member=member,
                household_id=household_id,
                permissions=claims.permissions,
                acting_as=acting_as,
                support=acting_as,
                org_id=target_org,
                request=request,
                auth_time=_auth_time(claims),
            )


async def attach_line_key(session: AsyncSession, household_id: uuid.UUID) -> None:
    """Put the household's line key on the request session, so split lines can be read.

    Row-level security hides the household row from a nominee, an acting-as product admin and a
    member on their first request (no membership row yet); for them the key is read on the
    system connection. The household was already resolved and authorised above.
    """
    await attach_key(session, household_id)
    if KEY_INFO not in session.info:
        async with system_session() as sys:
            await attach_key(session, household_id, source=sys)


async def _write_act_as_audit(
    request: Request,
    claims: TokenClaims,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    target_org: uuid.UUID,
) -> None:
    """Insert and commit one ``act_as`` audit row on a short-lived RLS (app-role) session."""
    async with SessionFactory() as audit_session:
        async with audit_session.begin():
            await set_rls_context(
                audit_session, household_id=str(household_id), user_id=str(user_id)
            )
            audit_session.add(
                AuditLog(
                    household_id=household_id,
                    actor_sub=claims.subject,
                    action="act_as",
                    method=request.method[:10],
                    path=request.url.path[:500],
                    target_org_id=target_org,
                )
            )


def _resolve_target_org(request: Request, claims: TokenClaims) -> tuple[uuid.UUID, bool, bool]:
    """Return ``(target_org, acting_as, nominee)``.

    ``X-Nominee-For`` asks to read another organization as its nominee; ``get_context`` checks that
    the caller really is an open nominee there and otherwise refuses.

    ``X-Act-As-Org`` is honoured only for product admins. From anyone else it is ignored (the
    request is served for the token's own org), so a stray header can never widen access.
    """
    nominee_for = request.headers.get(NOMINEE_HEADER)
    if nominee_for:
        try:
            return uuid.UUID(nominee_for), False, True
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=f"invalid {NOMINEE_HEADER}"
            ) from exc
    header = request.headers.get(ACT_AS_HEADER)
    if claims.product_admin and header:
        try:
            return uuid.UUID(header), True, False
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"invalid {ACT_AS_HEADER}",
            ) from exc
    if claims.org_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="token has no organization",
        )
    return claims.org_id, False, False


async def _check_revocation(
    session: AsyncSession,
    claims: TokenClaims,
    target_org: uuid.UUID,
    *,
    acting_as: bool = False,
) -> None:
    """401 if the token was issued strictly before the latest applicable revocation marker.

    One query takes the max ``not_before`` over:

    * ``(sub, target_org)``: this user in this org (member removed / role changed);
    * ``(sub, USER_WIDE_ORG)``: this user everywhere (user blocked / deleted);
    * ``(ORG_WIDE_SUB, org)``: everyone in the org (org deleted).

    The org-wide marker applies to the token's own org. When a product admin is acting-as, the
    target org's org-wide marker is skipped (support may still enter a deleted org, matching the
    inactive-household rule in ``get_context``), but the admin's home org is covered with both its
    per-user and its org-wide marker, so a revoked admin session cannot keep acting-as anywhere.

    ``not_before`` is written as a whole second (ceiling of the event time) and ``iat`` is whole
    seconds, so the strict ``iat < not_before`` lets ``iat == not_before`` through.
    """
    user_orgs = {target_org, USER_WIDE_ORG}
    org_wide_orgs: set[uuid.UUID] = set() if acting_as else {target_org}
    if acting_as and claims.org_id is not None:
        user_orgs.add(claims.org_id)
        org_wide_orgs.add(claims.org_id)
    criteria = and_(TokenRevocation.sub == claims.subject, TokenRevocation.org_id.in_(user_orgs))
    if org_wide_orgs:
        criteria = or_(
            criteria,
            and_(
                TokenRevocation.sub == ORG_WIDE_SUB,
                TokenRevocation.org_id.in_(org_wide_orgs),
            ),
        )
    not_before = (
        await session.execute(select(func.max(TokenRevocation.not_before)).where(criteria))
    ).scalar_one_or_none()
    if not_before is None:
        return
    if not_before.tzinfo is None:
        not_before = not_before.replace(tzinfo=UTC)
    if claims.iat < not_before.timestamp():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="token revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def lookup_household(org_id: uuid.UUID) -> HouseholdRef | None:
    """Find the household bound to ``org_id`` on the system (RLS-bypassing) connection.

    Under the RLS app role the household is invisible to a member on their first request (no
    membership row yet) and to an acting-as product admin, so this lookup cannot use the request
    session. It is read-only and returns identifiers only.
    """
    async with system_session() as s:
        row = (
            await s.execute(
                select(Household.id, Household.owner_user_id, Household.is_active).where(
                    Household.auth_org_id == org_id
                )
            )
        ).first()
    return HouseholdRef(id=row[0], owner_user_id=row[1], is_active=row[2]) if row else None


async def _create_household_for_org(
    session: AsyncSession,
    user: AppUser,
    claims: TokenClaims,
    target_org: uuid.UUID,
) -> uuid.UUID:
    """Create the org's household on its owner's first request; anyone else gets 409.

    Two concurrent first requests can both reach the INSERT. The unique ``auth_org_id`` makes the
    loser fail inside its savepoint, which is rolled back before re-selecting the winner's row.
    """
    if target_org != claims.org_id or claims.org_role != "owner":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="organization not initialised yet - ask the owner to sign in first",
        )
    try:
        async with session.begin_nested():
            household = await create_household(
                session,
                owner=user,
                name=claims.name or claims.email or "My organization",
                base_currency=None,
                auth_org_id=target_org,
            )
            return household.id
    except IntegrityError:
        existing = await lookup_household(target_org)
        if existing is None:
            raise
        # The savepoint rollback may have expired the user object; reload it explicitly (a lazy
        # refresh is not possible under asyncio).
        await session.refresh(user)
        return existing.id


def _auth_time(claims: TokenClaims) -> int | None:
    value = claims.raw.get("auth_time") if claims.raw else None
    return int(value) if isinstance(value, int | float) else None


FRESH_SIGN_IN_SECONDS = 600


def require_fresh_sign_in(ctx: RequestContext) -> None:
    """403 ``confirm_password`` unless the person typed their password in the last 10 minutes."""
    import time

    if ctx.auth_time is None or time.time() - ctx.auth_time > FRESH_SIGN_IN_SECONDS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="confirm_password")


async def _stamp_last_seen(session: AsyncSession, user: AppUser) -> None:
    """Note that this person used CountPanda, at most once an hour (nominee inactivity reads it)."""
    from datetime import datetime, timedelta

    now = datetime.now(UTC)
    if user.last_seen_at is None or user.last_seen_at < now - timedelta(hours=1):
        user.last_seen_at = now
        await session.flush()


async def _apply_invite_access(
    session: AsyncSession, household_id: uuid.UUID, user_id: uuid.UUID, member: HouseholdMember
) -> HouseholdMember:
    """On a member's first visit, apply the project access an admin chose for their email beforehand."""
    email = (
        await session.execute(select(AppUser.email).where(AppUser.id == user_id))
    ).scalar_one_or_none()
    if not email:
        return member
    row = (
        await session.execute(
            select(MemberInviteAccess).where(
                MemberInviteAccess.household_id == household_id,
                MemberInviteAccess.email == email.lower(),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return member
    member.can_view_shadow = bool(row.can_view_shadow)
    for grant in row.project_access or []:
        session.add(
            MemberProjectAccess(
                member_id=member.id,
                project_id=uuid.UUID(grant["project_id"]),
                access_level=ProjectAccessLevel(grant["access_level"]),
            )
        )
    await session.delete(row)
    await session.flush()
    await session.refresh(member, ["project_access"])
    return member


async def _upsert_member(
    session: AsyncSession,
    household_id: uuid.UUID,
    user_id: uuid.UUID,
    org_role: str,
    permissions: Iterable[str] = (),
) -> HouseholdMember:
    """Make the caller an active member with the token's org role (the token is authoritative).

    New members get no project access and no shadow visibility, except owners: ``owner`` always
    implies ``can_view_shadow`` (on insert and whenever the role becomes owner) and a demoted owner
    loses it. ``ON CONFLICT DO NOTHING`` keeps concurrent first requests from the same member
    from colliding.
    """
    is_owner = org_role == "owner"
    member = await _load_member(session, household_id, user_id)
    if member is None:
        await session.execute(
            pg_insert(HouseholdMember)
            .values(
                household_id=household_id,
                user_id=user_id,
                org_role=org_role,
                status=MemberStatus.active,
                relationship_type=MemberRelationship.collaborator,
                can_view_shadow=is_owner,
            )
            .on_conflict_do_nothing(index_elements=["household_id", "user_id"])
        )
        member = await _load_member(session, household_id, user_id)
        assert member is not None
        if not is_owner:
            member = await _apply_invite_access(session, household_id, user_id, member)
    granted = sorted(set(permissions))
    if member.token_permissions is None or sorted(member.token_permissions) != granted:
        # kept for work done without a token (the morning email); written only when it changes
        member.token_permissions = granted
        await session.flush()
    if (
        member.org_role != org_role
        or member.status != MemberStatus.active
        or (is_owner and not member.can_view_shadow)
    ):
        was_owner = member.org_role == "owner"
        member.org_role = org_role
        member.status = MemberStatus.active
        if is_owner:
            member.can_view_shadow = True
        elif was_owner:
            # shadow visibility came with ownership; a demoted owner loses it (R35)
            member.can_view_shadow = False
        await session.flush()
    return member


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
        .options(selectinload(HouseholdMember.project_access))
    )
    return result.scalar_one_or_none()


def require_permission(permission: str):
    """Dependency factory enforcing a token permission on the active household."""

    async def _checker(ctx: RequestContext = Depends(get_context)) -> RequestContext:
        if not ctx.has_permission(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"missing permission: {permission}",
            )
        return ctx

    return _checker


def require_any_permission(*permissions: str):
    """Dependency factory: the token carries at least one of ``permissions``."""

    async def _checker(ctx: RequestContext = Depends(get_context)) -> RequestContext:
        if not any(ctx.has_permission(p) for p in permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="missing permission: " + " or ".join(permissions),
            )
        return ctx

    return _checker


def require_household(ctx: RequestContext = Depends(get_context)) -> RequestContext:
    """Ensure the request is scoped to a household (always true once ``get_context`` succeeds)."""
    if ctx.household_id is None or (ctx.member is None and not ctx.acting_as and not ctx.nominee):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="no active household for this organization",
        )
    return ctx
