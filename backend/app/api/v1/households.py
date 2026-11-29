"""Households: list the caller's households. Creation moved to authYantra (organizations)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import RequestContext, get_claims, get_context, require_household
from app.core.security import TokenClaims
from app.models.enums import TransactionStatus
from app.models.household import Household, HouseholdMember
from app.models.transaction import Transaction
from app.schemas.household import HouseholdRead
from app.services.currencies import assert_known_currency, household_settings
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


class BaseCurrencyBody(BaseModel):
    base_currency: str = Field(min_length=3, max_length=3)


class FiscalYearBody(BaseModel):
    month: int = Field(ge=1, le=12)


@router.get("/households/current/settings")
async def read_settings(ctx: RequestContext = Depends(require_household)) -> dict:
    current = await household_settings(ctx.db, ctx.household_id)
    return {
        "name": current.name,
        "base_currency": current.base_currency,
        "fiscal_year_start_month": current.fiscal_year_start_month,
        "report_currency": ctx.member.report_currency if ctx.member is not None else None,
    }


async def _own_household(ctx: RequestContext) -> Household:
    household = (
        await ctx.db.execute(select(Household).where(Household.id == ctx.household_id))
    ).scalar_one_or_none()
    if household is None:  # row-level security hides it from a product admin acting-as
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="sign in as a member of the organisation to change its settings",
        )
    return household


@router.put("/households/current/base-currency")
async def set_base_currency(
    body: BaseCurrencyBody, ctx: RequestContext = Depends(require_household)
) -> dict:
    if not (ctx.member is not None and ctx.member.org_role == "owner"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="only owners can set the organisation's currency",
        )
    household = await _own_household(ctx)
    code = await assert_known_currency(ctx.db, body.base_currency)
    old = household.base_currency
    if old is not None and old != code:
        posted = (
            await ctx.db.execute(
                select(Transaction.id)
                .where(
                    Transaction.household_id == ctx.household_id,
                    Transaction.status == TransactionStatus.posted,
                    Transaction.deleted_at.is_(None),
                )
                .limit(1)
            )
        ).first()
        if posted is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="the organisation's currency cannot change once entries are posted",
            )
    household.base_currency = code
    await ctx.db.flush()
    await record_household(
        ctx, action="household.base_currency", details={"old": old, "new": code}
    )
    return {"base_currency": code}


@router.put("/households/current/fiscal-year")
async def set_fiscal_year(
    body: FiscalYearBody, ctx: RequestContext = Depends(require_household)
) -> dict:
    if not (ctx.member is not None and ctx.member.org_role in ("owner", "admin")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="only owners and admins can set the financial year",
        )
    household = await _own_household(ctx)
    old = household.fiscal_year_start_month
    household.fiscal_year_start_month = body.month
    await ctx.db.flush()
    await record_household(
        ctx, action="household.fiscal_year", details={"old": old, "new": body.month}
    )
    return {"fiscal_year_start_month": body.month}
