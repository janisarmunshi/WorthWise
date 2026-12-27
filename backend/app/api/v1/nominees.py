"""Nominees: owners name a trusted person; that person can ask for read-only access, which opens after the
owner's waiting period unless the owner refuses (or after the owner has been inactive, if turned on)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.services import rate_limit
from app.api.deps import RequestContext, get_context
from app.models.audit_log import AuditLog
from app.models.nominee import INACTIVITY_DAYS, WAIT_DAYS, Nominee, NomineeProject
from app.models.project import Project
from app.schemas.common import normalize_email
from app.services import nominees as svc

router = APIRouter(tags=["nominees"])

# more projects than any organization has; keeps one request from naming an unbounded list
MAX_PROJECTS = 500


class NomineeIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    wait_days: int = 7
    inactivity_days: int | None = None
    all_projects: bool = True
    project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_PROJECTS)
    # false: no email now; the nominee hears only once the owner has been away for ``inactivity_days``
    notify_now: bool = True

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("wait_days")
    @classmethod
    def _wait(cls, v: int) -> int:
        if v not in WAIT_DAYS:
            raise ValueError(f"waiting period must be one of {WAIT_DAYS} days")
        return v

    @field_validator("inactivity_days")
    @classmethod
    def _inactive(cls, v: int | None) -> int | None:
        if v is not None and v not in INACTIVITY_DAYS:
            raise ValueError(f"inactivity must be one of {INACTIVITY_DAYS} days, or off")
        return v


class NomineeUpdate(BaseModel):
    all_projects: bool
    project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_PROJECTS)


class ProjectRef(BaseModel):
    id: uuid.UUID
    name: str
    # still chosen, but archived: listed so the owner can see and untick it
    archived: bool


class NomineeRead(BaseModel):
    id: uuid.UUID
    email: str
    status: str
    wait_days: int
    inactivity_days: int | None
    requested_by: str | None
    opens_at: datetime | None
    opened_at: datetime | None
    all_projects: bool
    projects: list[ProjectRef]
    # false while the owner has chosen not to tell them
    notified: bool


class NominationRead(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    org_name: str
    status: str
    wait_days: int
    opens_at: datetime | None
    all_projects: bool
    project_names: list[str]


class AcceptIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


async def _project_refs(ctx: RequestContext, nominee_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[ProjectRef]]:
    """The chosen projects of several nominees in one query, by nominee, in name order."""
    out: dict[uuid.UUID, list[ProjectRef]] = {i: [] for i in nominee_ids}
    if not nominee_ids:
        return out
    rows = (
        await ctx.db.execute(
            select(NomineeProject.nominee_id, Project.id, Project.name, Project.is_archived)
            .join(Project, NomineeProject.project_id == Project.id)
            .where(NomineeProject.nominee_id.in_(nominee_ids), Project.deleted_at.is_(None))
            .order_by(Project.name, Project.id)
        )
    ).all()
    for nominee_id, pid, name, archived in rows:
        out[nominee_id].append(ProjectRef(id=pid, name=name, archived=archived))
    return out


def _to_read(n: Nominee, refs: list[ProjectRef]) -> NomineeRead:
    return NomineeRead(
        id=n.id, email=n.email, status=n.status, wait_days=n.wait_days, inactivity_days=n.inactivity_days,
        requested_by=n.requested_by, opens_at=n.opens_at, opened_at=n.opened_at,
        all_projects=n.all_projects, projects=refs, notified=n.notified_at is not None,
    )


async def _read(ctx: RequestContext, n: Nominee) -> NomineeRead:
    return _to_read(n, (await _project_refs(ctx, [n.id]))[n.id])


def _scope(read: NomineeRead) -> str:
    return svc.scope_label(read.all_projects, [p.name for p in read.projects])


def _log(ctx: RequestContext, action: str, read: NomineeRead) -> None:
    """One audit row per change an owner makes to a nominee; Activity shows these to owners only."""
    req = ctx.request
    ctx.db.add(
        AuditLog(
            household_id=ctx.household_id, actor_sub=ctx.user.auth_subject, action=action,
            method=(req.method if req is not None else "INTERNAL")[:10], path=(req.url.path if req is not None else "")[:500],
            details={"email": read.email, "scope": _scope(read)},
        )
    )


def _owner(ctx: RequestContext) -> None:
    if ctx.nominee or ctx.member is None or ctx.member.org_role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only owners manage nominees")


def _change(ctx: RequestContext, *, mail: bool = False) -> None:
    """Count a nominee change (and the email it sends) against the organisation's daily allowance."""
    rate_limit.hit("nominee-change", ctx.household_id)
    if mail:
        rate_limit.hit("nominee-mail", ctx.household_id)


async def _set_projects(ctx: RequestContext, n: Nominee, all_projects: bool, project_ids: list[uuid.UUID]) -> None:
    """Point a nominee at all projects or at a chosen few; every chosen one must be a live project here."""
    wanted = set() if all_projects else set(project_ids)
    if not all_projects:
        live = set(
            (
                await ctx.db.execute(
                    select(Project.id).where(
                        Project.id.in_(wanted), Project.household_id == ctx.household_id, Project.deleted_at.is_(None)
                    )
                )
            ).scalars()
        )
        if not wanted or live != wanted:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="choose at least one project of this organization"
            )
    n.all_projects = all_projects
    for link in [p for p in n.projects if p.project_id not in wanted]:
        n.projects.remove(link)
    have = {p.project_id for p in n.projects}
    for pid in wanted - have:
        n.projects.append(NomineeProject(household_id=ctx.household_id, project_id=pid))
    await ctx.db.flush()


async def _get(ctx: RequestContext, nominee_id: uuid.UUID) -> Nominee:
    n = (
        await ctx.db.execute(select(Nominee).where(Nominee.id == nominee_id, Nominee.household_id == ctx.household_id))
    ).scalar_one_or_none()
    if n is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="nominee not found")
    return n


# --- owners ----------------------------------------------------------------------------------

@router.get("/nominees", response_model=list[NomineeRead])
async def list_nominees(ctx: RequestContext = Depends(get_context)) -> list[NomineeRead]:
    _owner(ctx)
    rows = (await ctx.db.execute(select(Nominee).where(Nominee.household_id == ctx.household_id).order_by(Nominee.email))).scalars().all()
    refs = await _project_refs(ctx, [n.id for n in rows])
    return [_to_read(n, refs[n.id]) for n in rows]


@router.post("/nominees", response_model=NomineeRead, status_code=status.HTTP_201_CREATED)
async def add_nominee(payload: NomineeIn, ctx: RequestContext = Depends(get_context)) -> NomineeRead:
    _owner(ctx)
    if payload.email == (ctx.user.email or "").lower():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="you cannot be your own nominee")
    exists = (
        await ctx.db.execute(select(Nominee.id).where(Nominee.household_id == ctx.household_id, Nominee.email == payload.email))
    ).first()
    if exists:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this person is already a nominee")
    if not payload.notify_now and payload.inactivity_days is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="a nominee you do not tell now hears only after you have been away; choose how long",
        )
    raw, hashed = svc.new_token()
    n = Nominee(
        household_id=ctx.household_id, email=payload.email, status="invited", wait_days=payload.wait_days,
        inactivity_days=payload.inactivity_days, token_hash=hashed, created_by=ctx.user.id, projects=[],
    )
    ctx.db.add(n)
    await ctx.db.flush()
    await _set_projects(ctx, n, payload.all_projects, payload.project_ids)
    _change(ctx, mail=payload.notify_now)  # counted once every check has passed
    if payload.notify_now:
        await _tell(ctx, n, raw)
    read = await _read(ctx, n)
    _log(ctx, "nominee.add", read)
    return read


async def _tell(ctx: RequestContext, n: Nominee, raw: str) -> None:
    """Email the nominee their accept link now."""
    org = await svc.household_name(ctx.household_id)
    scope = _scope(await _read(ctx, n))
    svc.mail_nomination(n.email, org, ctx.user.display_name or ctx.user.email or "The owner", raw, n.wait_days, scope)
    n.notified_at = datetime.now(UTC)
    await ctx.db.flush()


@router.post("/nominees/{nominee_id}/notify", response_model=NomineeRead)
async def notify(nominee_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> NomineeRead:
    """Tell a nominee you had chosen not to tell yet."""
    _owner(ctx)
    n = await _get(ctx, nominee_id)
    if n.notified_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this nominee has already been told")
    _change(ctx, mail=True)
    raw, n.token_hash = svc.new_token()
    await _tell(ctx, n, raw)
    read = await _read(ctx, n)
    _log(ctx, "nominee.notify", read)
    return read


@router.patch("/nominees/{nominee_id}", response_model=NomineeRead)
async def update_projects(nominee_id: uuid.UUID, payload: NomineeUpdate, ctx: RequestContext = Depends(get_context)) -> NomineeRead:
    """Change which projects a nominee may see; it applies from the next request. A nominee who has
    been told hears about the change; one the owner has not told yet hears nothing."""
    _owner(ctx)
    n = await _get(ctx, nominee_id)
    before = _scope(await _read(ctx, n))
    await _set_projects(ctx, n, payload.all_projects, payload.project_ids)
    _change(ctx)
    read = await _read(ctx, n)
    after = _scope(read)
    if after != before:
        _log(ctx, "nominee.projects", read)
        if n.notified_at is not None:
            svc.mail_projects_changed(n.email, await svc.household_name(ctx.household_id), after)
    return read


@router.post("/nominees/{nominee_id}/refuse", response_model=NomineeRead)
async def refuse(nominee_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> NomineeRead:
    """Cancel a running request, or close access that already opened. The nomination stays."""
    _owner(ctx)
    n = await _get(ctx, nominee_id)
    if n.status not in ("requested", "open"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="there is no request or open access to refuse")
    _change(ctx, mail=True)
    n.status, n.opens_at, n.requested_at, n.requested_by, n.opened_at = "ready", None, None, None, None
    await ctx.db.flush()
    svc.mail_refused(n.email, await svc.household_name(ctx.household_id))
    read = await _read(ctx, n)
    _log(ctx, "nominee.refuse", read)
    return read


@router.delete("/nominees/{nominee_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(nominee_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> Response:
    _owner(ctx)
    n = await _get(ctx, nominee_id)
    _change(ctx)
    _log(ctx, "nominee.remove", await _read(ctx, n))
    await ctx.db.delete(n)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- nominees ----------------------------------------------------------------------------------

@router.get("/nominations", response_model=list[NominationRead])
async def my_nominations(ctx: RequestContext = Depends(get_context)) -> list[NominationRead]:
    """Organizations where you are a nominee, with where things stand."""
    return [
        NominationRead(
            id=n.id, org_id=org_id, org_name=name, status=n.status, wait_days=n.wait_days, opens_at=n.opens_at,
            all_projects=n.all_projects, project_names=names,
        )
        for n, name, org_id, names in await svc.mine(ctx.user.id)
    ]


@router.post("/nominations/accept", response_model=NominationRead)
async def accept(payload: AcceptIn, ctx: RequestContext = Depends(get_context)) -> NominationRead:
    """Accept a nomination from the emailed link; this ties it to the signed-in account."""
    found = await svc.find_by_token(payload.token)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="this nominee link is not valid any more")
    session = await svc.scoped_session(found.household_id, ctx.user.id)
    try:
        n = await session.get(Nominee, found.id)
        if n is None or n.token_hash != svc.token_hash(payload.token):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="this nominee link is not valid any more")
        n.nominee_user_id, n.status, n.token_hash = ctx.user.id, "ready", None
        org_name, org_id = await svc.household_info(n.household_id)
        names = await svc.project_names(session, n)
        result = NominationRead(
            id=n.id, org_id=org_id, org_name=org_name, status=n.status, wait_days=n.wait_days, opens_at=None,
            all_projects=n.all_projects, project_names=names,
        )
        await session.commit()
        return result
    finally:
        await session.close()


@router.post("/nominations/{nominee_id}/request", response_model=NominationRead)
async def request_access(nominee_id: uuid.UUID, ctx: RequestContext = Depends(get_context)) -> NominationRead:
    """Ask for read-only access; it opens after the owner's waiting period unless they refuse."""
    found = await svc.find_mine(nominee_id, ctx.user.id)
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="nomination not found")
    session = await svc.scoped_session(found.household_id, ctx.user.id)
    try:
        n = await session.get(Nominee, found.id)
        if n is None or n.nominee_user_id != ctx.user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="nomination not found")
        if n.status != "ready":
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="access is already requested or open")
        now = datetime.now(UTC)
        # this emails the organisation's owners; the nominee has an allowance of their own, so they can
        # neither use up the owners' emails nor be blocked by them
        rate_limit.hit("nominee-request", f"{n.household_id}:{ctx.user.id}")
        n.status, n.requested_by, n.requested_at = "requested", "request", now
        n.opens_at = now + timedelta(days=n.wait_days)
        org_name, org_id = await svc.household_info(n.household_id)
        names = await svc.project_names(session, n)
        scope = svc.scope_label(n.all_projects, names)
        for email in await svc.owner_emails(n.household_id):
            svc.mail_request_to_owner(email, org_name, ctx.user.email or n.email, n.opens_at, "request", scope)
        result = NominationRead(
            id=n.id, org_id=org_id, org_name=org_name, status=n.status, wait_days=n.wait_days, opens_at=n.opens_at,
            all_projects=n.all_projects, project_names=names,
        )
        await session.commit()
        return result
    finally:
        await session.close()
