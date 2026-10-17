"""Households: list the caller's households. Creation moved to authYantra (organizations)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, get_claims, get_context
from app.core.security import TokenClaims
from app.models.household import Household, HouseholdMember
from app.schemas.household import HouseholdRead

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


@router.post("/households", status_code=status.HTTP_410_GONE)
async def create_household_endpoint(_claims: TokenClaims = Depends(get_claims)) -> None:
    """Gone: a household is created on its authYantra organization owner's first request."""
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="organizations are created in authYantra",
    )
