"""Households: list the caller's households. Creation moved to authYantra (organizations)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import RequestContext, get_claims, get_context, require_household
from app.core.security import TokenClaims
from app.models.household import Household, HouseholdMember
from app.schemas.household import HouseholdRead
from app.services.locks import get_lock_date
from app.services.txn_audit import record_household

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


class LockDateBody(BaseModel):
    lock_date: date | None = None


@router.get("/households/current/lock-date")
async def read_lock_date(ctx: RequestContext = Depends(require_household)) -> dict[str, date | None]:
    return {"lock_date": await get_lock_date(ctx.db, household_id=ctx.household_id)}


@router.put("/households/current/lock-date")
async def set_lock_date(
    body: LockDateBody, ctx: RequestContext = Depends(require_household)
) -> dict[str, date | None]:
    # Product admins acting-as an organization hold owner powers (ruling R3); the act-as is audited.
    is_owner = ctx.acting_as or (ctx.member is not None and ctx.member.org_role == "owner")
    if not is_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only owners can set the lock date")
    household = (
        await ctx.db.execute(select(Household).where(Household.id == ctx.household_id))
    ).scalar_one()
    old_lock = household.lock_date
    household.lock_date = body.lock_date
    await ctx.db.flush()
    await record_household(
        ctx,
        action="household.lock_date",
        details={
            "old": old_lock.isoformat() if old_lock else None,
            "new": body.lock_date.isoformat() if body.lock_date else None,
        },
    )
    return {"lock_date": household.lock_date}
