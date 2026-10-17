"""Currencies and exchange rates (Phase 2 — multi-currency)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import RequestContext, get_context, require_household
from app.models.currency import Currency, ExchangeRate
from app.schemas.currency import (
    ConvertResult,
    CurrencyRead,
    ExchangeRateCreate,
    ExchangeRateRead,
)
from app.services.fx import RateNotFoundError, convert

router = APIRouter(tags=["fx"])


@router.get("/currencies", response_model=list[CurrencyRead])
async def list_currencies(ctx: RequestContext = Depends(get_context)) -> list[CurrencyRead]:
    result = await ctx.db.execute(select(Currency).order_by(Currency.code))
    return [CurrencyRead.model_validate(c) for c in result.scalars().all()]


@router.get("/exchange-rates", response_model=list[ExchangeRateRead])
async def list_exchange_rates(
    base: str | None = Query(default=None, min_length=3, max_length=3),
    quote: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: RequestContext = Depends(require_household),
) -> list[ExchangeRateRead]:
    # RLS already limits rows to this household + global (household_id NULL) feed.
    stmt = select(ExchangeRate)
    if base:
        stmt = stmt.where(ExchangeRate.base_currency == base.upper())
    if quote:
        stmt = stmt.where(ExchangeRate.quote_currency == quote.upper())
    stmt = stmt.order_by(ExchangeRate.as_of_date.desc()).limit(200)
    result = await ctx.db.execute(stmt)
    return [ExchangeRateRead.model_validate(r) for r in result.scalars().all()]


@router.post(
    "/exchange-rates",
    response_model=ExchangeRateRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_exchange_rate(
    payload: ExchangeRateCreate,
    ctx: RequestContext = Depends(require_household),
) -> ExchangeRateRead:
    rate = ExchangeRate(
        household_id=ctx.household_id,
        base_currency=payload.base_currency.upper(),
        quote_currency=payload.quote_currency.upper(),
        rate=payload.rate,
        as_of_date=payload.as_of_date,
        source=payload.source,
        created_by=ctx.user.id,
    )
    ctx.db.add(rate)
    await ctx.db.flush()
    return ExchangeRateRead.model_validate(rate)


@router.get("/exchange-rates/convert", response_model=ConvertResult)
async def convert_amount(
    from_currency: str = Query(alias="from", min_length=3, max_length=3),
    to_currency: str = Query(alias="to", min_length=3, max_length=3),
    amount: Decimal = Query(ge=0),
    on_date: date = Query(alias="date", default_factory=date.today),
    ctx: RequestContext = Depends(require_household),
) -> ConvertResult:
    try:
        converted, resolved = await convert(
            ctx.db,
            amount=amount,
            base=from_currency,
            quote=to_currency,
            on_date=on_date,
            household_id=ctx.household_id,
        )
    except RateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ConvertResult(
        from_currency=from_currency.upper(),
        to_currency=to_currency.upper(),
        on_date=on_date,
        amount=amount,
        rate=resolved.rate,
        converted=converted,
        rate_as_of=resolved.as_of_date,
    )
