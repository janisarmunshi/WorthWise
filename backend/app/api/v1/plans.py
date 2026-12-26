"""Monthly plan API: a project's month (projected original/current, actual, difference) and edits."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.project import Project
from app.schemas.plan import PERIOD, CashFlowRead, OrgPlanRead, PlanFigureUpdate, PlanRead
from app.services import plan as plans

router = APIRouter(tags=["plans"])


async def _readable(ctx: RequestContext, project_id: uuid.UUID) -> None:
    exists = (await ctx.db.execute(
        select(Project.id).where(Project.id == project_id, Project.household_id == ctx.household_id,
                                 Project.deleted_at.is_(None))
    )).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="project not found")
    if not ctx.can_access_project(project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no access to this project")


@router.get("/plans/organization", response_model=OrgPlanRead)
async def get_org_plan(
    period: str = Query(pattern=PERIOD),
    ctx: RequestContext = Depends(require_household),
) -> OrgPlanRead:
    # the total covers every project, so only someone who can open every project sees it
    if not ctx.sees_all_projects:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="needs access to every project")
    return await plans.org_plan_view(ctx, period)


@router.get("/plans/cash-flow", response_model=CashFlowRead)
async def get_cash_flow(
    project_id: uuid.UUID | None = None,
    months_back: int = Query(default=3, ge=0, le=12),
    months_ahead: int = Query(default=6, ge=3, le=12),
    ctx: RequestContext = Depends(require_household),
) -> CashFlowRead:
    if project_id is None:
        if not ctx.sees_all_projects:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="needs access to every project")
    else:
        await _readable(ctx, project_id)
    return await plans.cash_flow(ctx, project_id, months_back, months_ahead)


@router.get("/plans/{project_id}", response_model=PlanRead)
async def get_plan(
    project_id: uuid.UUID,
    period: str = Query(pattern=PERIOD),
    ctx: RequestContext = Depends(require_household),
) -> PlanRead:
    await _readable(ctx, project_id)
    return await plans.plan_view(ctx, project_id, period)


@router.put("/plans/{project_id}/lines/{account_id}", response_model=PlanRead)
async def set_plan_figure(
    project_id: uuid.UUID,
    account_id: uuid.UUID,
    payload: PlanFigureUpdate,
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> PlanRead:
    await _readable(ctx, project_id)
    ctx.require_project_write(project_id)
    await plans.set_figure(ctx, project_id, account_id, payload.period, payload.amount, payload.this_month_only)
    return await plans.plan_view(ctx, project_id, payload.period)


@router.delete("/plans/{project_id}/lines/{account_id}", response_model=PlanRead)
async def use_plan_suggestion(
    project_id: uuid.UUID,
    account_id: uuid.UUID,
    period: str = Query(pattern=PERIOD),
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> PlanRead:
    await _readable(ctx, project_id)
    ctx.require_project_write(project_id)
    await plans.use_suggestion(ctx, project_id, account_id, period)
    return await plans.plan_view(ctx, project_id, period)
