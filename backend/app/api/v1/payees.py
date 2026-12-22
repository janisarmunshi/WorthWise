"""Payees — normalized counterparties for transaction rule matching/renaming."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.payee import Payee, PayeeKnown
from app.schemas.payee import PayeeCreate, PayeeRead
from app.services.account_visibility import hidden_payee_ids

router = APIRouter(tags=["payees"])


@router.get("/payees", response_model=list[PayeeRead])
async def list_payees(ctx: RequestContext = Depends(require_household)) -> list[PayeeRead]:
    result = await ctx.db.execute(
        select(Payee).where(Payee.household_id == ctx.household_id).order_by(Payee.name)
    )
    hidden = await hidden_payee_ids(ctx)  # used only in projects the caller can't open
    return [PayeeRead.model_validate(p) for p in result.scalars().all() if p.id not in hidden]


@router.post("/payees", response_model=PayeeRead, status_code=status.HTTP_201_CREATED)
async def create_payee(
    payload: PayeeCreate,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> PayeeRead:
    existing = (
        await ctx.db.execute(
            select(Payee).where(Payee.household_id == ctx.household_id, Payee.name == payload.name)
        )
    ).scalar_one_or_none()
    if existing is not None:
        if existing.id in await hidden_payee_ids(ctx):
            # "already exists" would tell them the name is used in a project they can't open; they
            # typed the name themselves, so they get the same payee, and from now on it answers like
            # one they made (listed, and "already exists" next time)
            ctx.db.add(PayeeKnown(household_id=ctx.household_id, user_id=ctx.user.id, payee_id=existing.id))
            await ctx.db.flush()
            return PayeeRead.model_validate(existing)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"payee '{payload.name}' already exists")

    payee = Payee(household_id=ctx.household_id, name=payload.name)
    ctx.db.add(payee)
    await ctx.db.flush()
    return PayeeRead.model_validate(payee)
