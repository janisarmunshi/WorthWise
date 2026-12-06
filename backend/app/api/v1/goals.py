"""Savings goals. Progress is the linked account's balance, which the screen already has."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_permission
from app.models.account import Account
from app.models.goal import Goal
from app.schemas.goal import GoalIn, GoalRead, GoalUpdate
from app.services.currencies import assert_known_currency

router = APIRouter(tags=["goals"])


async def _get(ctx: RequestContext, goal_id: uuid.UUID) -> Goal:
    goal = (await ctx.db.execute(select(Goal).where(Goal.id == goal_id, Goal.household_id == ctx.household_id))).scalar_one_or_none()
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="goal not found")
    return goal


async def _check_account(ctx: RequestContext, account_id: uuid.UUID | None) -> None:
    if account_id is None:
        return
    found = (await ctx.db.execute(select(Account.id).where(Account.id == account_id, Account.household_id == ctx.household_id))).first()
    if found is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="unknown account")


@router.get("/goals", response_model=list[GoalRead])
async def list_goals(ctx: RequestContext = Depends(require_permission("budget.manage"))) -> list[Goal]:
    return list((await ctx.db.execute(select(Goal).where(Goal.household_id == ctx.household_id).order_by(Goal.target_date.asc().nulls_last(), Goal.name))).scalars())


@router.post("/goals", response_model=GoalRead, status_code=status.HTTP_201_CREATED)
async def create_goal(payload: GoalIn, ctx: RequestContext = Depends(require_permission("budget.manage"))) -> Goal:
    await _check_account(ctx, payload.account_id)
    goal = Goal(
        household_id=ctx.household_id, name=payload.name, target_amount=payload.target_amount,
        currency=await assert_known_currency(ctx.db, payload.currency), target_date=payload.target_date,
        account_id=payload.account_id, notes=payload.notes,
    )
    ctx.db.add(goal)
    await ctx.db.flush()
    return goal


@router.patch("/goals/{goal_id}", response_model=GoalRead)
async def update_goal(goal_id: uuid.UUID, payload: GoalUpdate, ctx: RequestContext = Depends(require_permission("budget.manage"))) -> Goal:
    goal = await _get(ctx, goal_id)
    data = payload.model_dump(exclude_unset=True)
    if "account_id" in data:
        await _check_account(ctx, data["account_id"])
    for key, value in data.items():
        if value is not None or key in ("target_date", "account_id", "notes"):
            setattr(goal, key, value)
    await ctx.db.flush()
    return goal


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_goal(goal_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("budget.manage"))) -> Response:
    await ctx.db.delete(await _get(ctx, goal_id))
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
