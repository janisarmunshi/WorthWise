"""Transaction rules CRUD. See app.services.rules for the evaluation logic and the supported
condition/action field & operator sets.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.rule import Rule
from app.schemas.rule import RuleCreate, RuleRead, RuleUpdate
from app.services.headings import assert_posting_accounts
from app.services.rule_visibility import visible_rules

_ACCOUNT_ACTION_FIELDS = {"category_account_id", "account_id"}


async def _assert_no_heading_targets(ctx: RequestContext, actions: list[dict]) -> None:
    ids: list[uuid.UUID] = []
    for a in actions:
        if a.get("field") in _ACCOUNT_ACTION_FIELDS and a.get("value"):
            try:
                ids.append(uuid.UUID(str(a["value"])))
            except ValueError:
                continue
    if ids:
        await assert_posting_accounts(ctx.db, household_id=ctx.household_id, account_ids=ids)

router = APIRouter(tags=["rules"])


async def _get_owned_rule(ctx: RequestContext, rule_id: uuid.UUID) -> Rule:
    result = await ctx.db.execute(
        select(Rule).where(Rule.id == rule_id, Rule.household_id == ctx.household_id)
    )
    rule = result.scalar_one_or_none()
    if rule is None or not await visible_rules(ctx, [rule]):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="rule not found")
    return rule


@router.get("/rules", response_model=list[RuleRead])
async def list_rules(ctx: RequestContext = Depends(require_household)) -> list[RuleRead]:
    result = await ctx.db.execute(select(Rule).where(Rule.household_id == ctx.household_id))
    return [RuleRead.model_validate(r) for r in await visible_rules(ctx, result.scalars().all())]


@router.post("/rules", response_model=RuleRead, status_code=status.HTTP_201_CREATED)
async def create_rule(
    payload: RuleCreate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RuleRead:
    await _assert_no_heading_targets(ctx, [a.model_dump() for a in payload.actions])
    rule = Rule(
        household_id=ctx.household_id,
        stage=payload.stage,
        conditions=[c.model_dump() for c in payload.conditions],
        actions=[a.model_dump() for a in payload.actions],
        is_active=payload.is_active,
        created_by=ctx.user.id,
    )
    ctx.db.add(rule)
    await ctx.db.flush()
    return RuleRead.model_validate(rule)


@router.patch("/rules/{rule_id}", response_model=RuleRead)
async def update_rule(
    rule_id: uuid.UUID,
    payload: RuleUpdate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> RuleRead:
    rule = await _get_owned_rule(ctx, rule_id)
    data = payload.model_dump(exclude_unset=True)
    if "conditions" in data:
        data["conditions"] = [c if isinstance(c, dict) else c.model_dump() for c in data["conditions"]]
    if "actions" in data:
        data["actions"] = [a if isinstance(a, dict) else a.model_dump() for a in data["actions"]]
    if "actions" in data:
        await _assert_no_heading_targets(ctx, data["actions"])
    for field, value in data.items():
        setattr(rule, field, value)
    if data and ctx.accessible_project_ids() is not None:
        # it stays visible to whoever last changed it, so rewriting a rule can't test hidden names
        rule.created_by = ctx.user.id
    await ctx.db.flush()
    return RuleRead.model_validate(rule)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def delete_rule(
    rule_id: uuid.UUID,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> None:
    rule = await _get_owned_rule(ctx, rule_id)
    await ctx.db.delete(rule)
    await ctx.db.flush()
