"""Projects within the active household."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.enums import ProjectAccessLevel, TransactionStatus
from app.models.project import Project
from app.models.transaction import Transaction
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.services.currencies import assert_known_currency, household_currency

router = APIRouter(tags=["projects"])


async def _get_owned_project(ctx: RequestContext, project_id: uuid.UUID) -> Project:
    result = await ctx.db.execute(
        select(Project).where(
            Project.id == project_id,
            Project.household_id == ctx.household_id,
            Project.deleted_at.is_(None),
        )
    )
    project = result.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="project not found")
    return project


def _read(ctx: RequestContext, project: Project) -> ProjectRead:
    """The project, plus whether the caller sees (and so may enter) full amounts in it."""
    read = ProjectRead.model_validate(project)
    read.full_amounts = ctx.can_view_shadow(project.id)
    read.can_write = ctx.can_access_project(project.id, ProjectAccessLevel.editor)
    return read


@router.get("/projects", response_model=list[ProjectRead])
async def list_projects(
    include_archived: bool = False,
    ctx: RequestContext = Depends(require_household),
) -> list[ProjectRead]:
    stmt = select(Project).where(
        Project.household_id == ctx.household_id,
        Project.deleted_at.is_(None),
    )
    if not include_archived:
        stmt = stmt.where(Project.is_archived.is_(False))
    accessible = ctx.accessible_project_ids()
    if accessible is not None:
        stmt = stmt.where(Project.id.in_(accessible))
    stmt = stmt.order_by(Project.sort_order, Project.created_at)
    result = await ctx.db.execute(stmt)
    return [_read(ctx, p) for p in result.scalars().all()]


@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    ctx: RequestContext = Depends(require_permission("project.manage")),
) -> ProjectRead:
    # The organisation's currency comes first; a request without one gets it.
    organisation = await household_currency(ctx.db, ctx.household_id)
    currency = (
        await assert_known_currency(ctx.db, payload.base_currency)
        if payload.base_currency
        else organisation
    )
    project = Project(
        household_id=ctx.household_id,
        name=payload.name,
        description=payload.description,
        color=payload.color,
        icon=payload.icon,
        base_currency=currency,
        sort_order=payload.sort_order,
    )
    ctx.db.add(project)
    await ctx.db.flush()
    return _read(ctx, project)


@router.patch("/projects/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    ctx: RequestContext = Depends(require_permission("project.manage")),
) -> ProjectRead:
    project = await _get_owned_project(ctx, project_id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("base_currency"):
        data["base_currency"] = await assert_known_currency(ctx.db, data["base_currency"])
    else:
        data.pop("base_currency", None)  # a project always keeps a currency
    if data.get("base_currency") and data["base_currency"] != project.base_currency:
        posted = (
            await ctx.db.execute(
                select(Transaction.id)
                .where(
                    Transaction.project_id == project.id,
                    Transaction.status == TransactionStatus.posted,
                    Transaction.deleted_at.is_(None),
                )
                .limit(1)
            )
        ).first()
        if posted is not None:
            # every stored rate in the project points at the current currency
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="a project with posted entries cannot change its currency",
            )
    for field, value in data.items():
        setattr(project, field, value)
    await ctx.db.flush()
    return _read(ctx, project)


@router.post("/projects/{project_id}/archive", response_model=ProjectRead)
async def archive_project(
    project_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("project.manage")),
) -> ProjectRead:
    project = await _get_owned_project(ctx, project_id)
    project.is_archived = True
    await ctx.db.flush()
    return _read(ctx, project)
