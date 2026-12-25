"""Instrument API scaffold for CountPanda nature-specific asset and service records."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.instrument import Instrument
from app.schemas.instrument import InstrumentCreate, InstrumentRead
from app.services.currencies import assert_known_currency

router = APIRouter(tags=["instruments"])


@router.get("/instruments", response_model=list[InstrumentRead])
async def list_instruments(
    ctx: RequestContext = Depends(require_household),
) -> list[InstrumentRead]:
    stmt = select(Instrument).where(
        Instrument.household_id == ctx.household_id,
    )
    result = await ctx.db.execute(stmt)
    return [
        InstrumentRead.model_validate(item)
        for item in result.scalars().all()
        if (
            ctx.sees_org_wide
            if item.project_id is None
            else ctx.can_access_project(item.project_id)
        )
    ]


@router.post("/instruments", response_model=InstrumentRead, status_code=status.HTTP_201_CREATED)
async def create_instrument(
    payload: InstrumentCreate,
    ctx: RequestContext = Depends(require_permission("instrument.manage")),
) -> InstrumentRead:
    if payload.project_id is not None:
        ctx.require_project_write(payload.project_id)
    instrument = Instrument(
        household_id=ctx.household_id,
        project_id=payload.project_id,
        name=payload.name,
        kind=payload.kind,
        provider=payload.provider,
        status=payload.status,
        currency=await assert_known_currency(ctx.db, payload.currency),
        amount=float(payload.amount),
        start_date=payload.start_date,
        end_date=payload.end_date,
        details=payload.details,
    )
    ctx.db.add(instrument)
    await ctx.db.flush()
    return InstrumentRead.model_validate(instrument)
