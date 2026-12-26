"""Budget API: monthly spending limits for a project or the whole organization."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.budget import Budget
from app.models.project import Project
from app.schemas.budget import BudgetCreate, BudgetRead, BudgetUpdate
from app.schemas.report import MissingRate
from app.services.budgets import MissingRates, compute_budget_spend
from app.services.currencies import household_currency

router = APIRouter(tags=["budgets"])


async def _read(ctx: RequestContext, budget: Budget, view) -> BudgetRead:
    try:
        spent = await compute_budget_spend(
            ctx.db, household_id=budget.household_id, project_id=budget.project_id,
            period=budget.period, view=view, currency=budget.currency,
        )
    except MissingRates as exc:
        missing = [
            MissingRate(from_currency=a, to_currency=b, on_date=on)
            for (a, b), on in sorted(exc.missing.items())
        ]
        return BudgetRead.from_budget(budget, spent=None, missing_rates=missing)
    return BudgetRead.from_budget(budget, spent=spent)


@router.get("/budgets", response_model=list[BudgetRead])
async def list_budgets(
    ctx: RequestContext = Depends(require_household),
) -> list[BudgetRead]:
    stmt = select(Budget).where(Budget.household_id == ctx.household_id)
    result = await ctx.db.execute(stmt)
    view = await ctx.balance_view()
    # a budget of a project the caller cannot open is not theirs to see; nor, unless they see every
    # project, one of the whole organization (its spending adds up every project)
    return [
        await _read(ctx, budget, view)
        for budget in result.scalars().all()
        if (
            ctx.sees_all_projects
            if budget.project_id is None
            else ctx.can_access_project(budget.project_id)
        )
    ]


@router.post("/budgets", response_model=BudgetRead, status_code=status.HTTP_201_CREATED)
async def create_budget(
    payload: BudgetCreate,
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> BudgetRead:
    if payload.project_id is None:
        if not ctx.sees_all_projects:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="needs access to every project")
        currency = await household_currency(ctx.db, ctx.household_id)
    else:
        ctx.require_project_write(payload.project_id)
        currency = (
            await ctx.db.execute(
                select(Project.base_currency).where(
                    Project.id == payload.project_id, Project.household_id == ctx.household_id
                )
            )
        ).scalar_one_or_none()
        if currency is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    budget = Budget(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        name=payload.name,
        kind=payload.kind,
        currency=currency,
        period=payload.period,
        limit_amount=float(payload.limit_amount),
        notes=payload.notes,
        carry_forward=payload.carry_forward,
    )
    ctx.db.add(budget)
    await ctx.db.flush()
    await ctx.db.refresh(budget)
    return await _read(ctx, budget, await ctx.balance_view())


async def _own_budget(ctx: RequestContext, budget_id) -> Budget:
    budget = (await ctx.db.execute(
        select(Budget).where(Budget.id == budget_id, Budget.household_id == ctx.household_id)
    )).scalar_one_or_none()
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="budget not found")
    if budget.project_id is None:
        if not ctx.sees_all_projects:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no access to this budget")
    else:
        ctx.require_project_write(budget.project_id)
    return budget


@router.patch("/budgets/{budget_id}", response_model=BudgetRead)
async def update_budget(
    budget_id: uuid.UUID,
    payload: BudgetUpdate,
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> BudgetRead:
    budget = await _own_budget(ctx, budget_id)
    if payload.limit_amount is not None:
        budget.limit_amount = payload.limit_amount
    if payload.carry_forward is not None:
        budget.carry_forward = payload.carry_forward
    await ctx.db.flush()
    return await _read(ctx, budget, await ctx.balance_view())


@router.delete("/budgets/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(
    budget_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> None:
    await ctx.db.delete(await _own_budget(ctx, budget_id))
    await ctx.db.flush()
