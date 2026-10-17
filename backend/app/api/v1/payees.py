"""Payees — normalized counterparties for transaction rule matching/renaming."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.payee import Payee
from app.schemas.payee import PayeeCreate, PayeeRead

router = APIRouter(tags=["payees"])


@router.get("/payees", response_model=list[PayeeRead])
async def list_payees(ctx: RequestContext = Depends(require_household)) -> list[PayeeRead]:
    result = await ctx.db.execute(
        select(Payee).where(Payee.household_id == ctx.household_id).order_by(Payee.name)
    )
    return [PayeeRead.model_validate(p) for p in result.scalars().all()]


@router.post("/payees", response_model=PayeeRead, status_code=status.HTTP_201_CREATED)
async def create_payee(
    payload: PayeeCreate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> PayeeRead:
    existing = await ctx.db.execute(
        select(Payee.id).where(Payee.household_id == ctx.household_id, Payee.name == payload.name)
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"payee '{payload.name}' already exists")

    payee = Payee(household_id=ctx.household_id, name=payload.name)
    ctx.db.add(payee)
    await ctx.db.flush()
    return PayeeRead.model_validate(payee)
