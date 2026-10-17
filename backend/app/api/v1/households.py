"""Households: list the caller's households and create a new one (becomes its owner)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy import select

from app.api.deps import RequestContext, get_context
from app.models.household import Household, HouseholdMember
from app.schemas.household import HouseholdCreate, HouseholdRead
from app.services.provisioning import create_household

router = APIRouter(tags=["households"])


@router.get("/households", response_model=list[HouseholdRead])
async def list_households(ctx: RequestContext = Depends(get_context)) -> list[HouseholdRead]:
    result = await ctx.db.execute(
        select(Household)
        .join(HouseholdMember, HouseholdMember.household_id == Household.id)
        .where(HouseholdMember.user_id == ctx.user.id)
        .order_by(Household.created_at)
    )
    return [HouseholdRead.model_validate(h) for h in result.scalars().all()]


@router.post(
    "/households",
    response_model=HouseholdRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_household_endpoint(
    payload: HouseholdCreate,
    ctx: RequestContext = Depends(get_context),
) -> HouseholdRead:
    household = await create_household(
        ctx.db,
        owner=ctx.user,
        name=payload.name,
        base_currency=payload.base_currency,
    )
    await ctx.db.flush()
    return HouseholdRead.model_validate(household)
