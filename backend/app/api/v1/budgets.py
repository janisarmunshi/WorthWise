"""Budget API scaffold for WorthWise project and household budget envelopes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.budget import Budget
from app.schemas.budget import BudgetCreate, BudgetRead
from app.services.budgets import compute_budget_spend

router = APIRouter(tags=["budgets"])


@router.get("/budgets", response_model=list[BudgetRead])
async def list_budgets(
    ctx: RequestContext = Depends(require_household),
) -> list[BudgetRead]:
    stmt = select(Budget).where(Budget.household_id == ctx.household_id)
    result = await ctx.db.execute(stmt)
    budgets = list(result.scalars().all())
    view = await ctx.balance_view()
    reads = []
    for budget in budgets:
        spent = await compute_budget_spend(
            ctx.db, household_id=budget.household_id, project_id=budget.project_id, period=budget.period,
            view=view,
        )
        reads.append(BudgetRead.from_budget(budget, spent=spent))
    return reads


@router.post("/budgets", response_model=BudgetRead, status_code=status.HTTP_201_CREATED)
async def create_budget(
    payload: BudgetCreate,
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> BudgetRead:
    budget = Budget(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        name=payload.name,
        kind=payload.kind,
        currency=payload.currency.upper(),
        period=payload.period,
        limit_amount=float(payload.limit_amount),
        notes=payload.notes,
    )
    ctx.db.add(budget)
    await ctx.db.flush()
    spent = await compute_budget_spend(
        ctx.db, household_id=budget.household_id, project_id=budget.project_id, period=budget.period,
        view=await ctx.balance_view(),
    )
    return BudgetRead.from_budget(budget, spent=spent)
