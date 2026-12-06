"""Currencies and exchange rates (Phase 2 — multi-currency)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, get_context, require_household
from app.models.currency import Currency, ExchangeRate
from app.schemas.currency import (
    ConvertResult,
    CurrencyRead,
    ExchangeRateCreate,
    ExchangeRateRead,
)
from app.services.currencies import assert_known_currency
from app.services.fx import RateNotFoundError, convert
from app.services.txn_audit import record_household

router = APIRouter(tags=["fx"])


@router.get("/currencies", response_model=list[CurrencyRead])
async def list_currencies(ctx: RequestContext = Depends(get_context)) -> list[CurrencyRead]:
    result = await ctx.db.execute(select(Currency).order_by(Currency.code))
    return [CurrencyRead.model_validate(c) for c in result.scalars().all()]


def _require_rate_admin(ctx: RequestContext) -> None:
    """Owners and admins only; a product admin acting-as holds owner powers (ruling R3)."""
    if ctx.acting_as or (ctx.member is not None and ctx.member.org_role in ("owner", "admin")):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="only owners and admins can change exchange rates",
    )


def _rate_details(rate: ExchangeRate, **extra) -> dict:
    return {
        "base": rate.base_currency,
        "quote": rate.quote_currency,
        "valid_from": rate.as_of_date.isoformat(),
        **extra,
    }


@router.post("/exchange-rates/refresh")
async def refresh_feed_rates(ctx: RequestContext = Depends(require_household)) -> dict[str, int | str]:
    """Fetch today's rates from the public feed now. Owners and admins only; the feed is sent nothing."""
    from app.services import rate_feed

    if not (ctx.acting_as or (ctx.member is not None and ctx.member.org_role in ("owner", "admin"))):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only owners and admins can refresh the rates")
    try:
        day, rates = await rate_feed.fetch()
    except rate_feed.FeedError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"added": await rate_feed.store(ctx.db, day, rates), "as_of": day.isoformat()}


@router.get("/exchange-rates", response_model=list[ExchangeRateRead])
async def list_exchange_rates(
    base: str | None = Query(default=None, min_length=3, max_length=3),
    quote: str | None = Query(default=None, min_length=3, max_length=3),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    ctx: RequestContext = Depends(require_household),
) -> list[ExchangeRateRead]:
    # RLS already limits rows to this household + global (household_id NULL) feed.
    stmt = select(ExchangeRate)
    if base:
        stmt = stmt.where(ExchangeRate.base_currency == base.upper())
    if quote:
        stmt = stmt.where(ExchangeRate.quote_currency == quote.upper())
    stmt = stmt.order_by(
        ExchangeRate.as_of_date.desc(),
        ExchangeRate.base_currency,
        ExchangeRate.quote_currency,
        ExchangeRate.id,
    ).limit(limit).offset(offset)
    result = await ctx.db.execute(stmt)
    return [ExchangeRateRead.model_validate(r) for r in result.scalars().all()]


@router.post(
    "/exchange-rates",
    response_model=ExchangeRateRead,
    status_code=status.HTTP_201_CREATED,
)
async def save_exchange_rate(
    payload: ExchangeRateCreate,
    ctx: RequestContext = Depends(require_household),
) -> ExchangeRateRead:
    """Add a rate, or replace the household's rate for the same pair and valid-from date."""
    _require_rate_admin(ctx)
    base = await assert_known_currency(ctx.db, payload.base_currency)
    quote = await assert_known_currency(ctx.db, payload.quote_currency)
    if base == quote:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="a rate needs two different currencies",
        )
    rate = (
        await ctx.db.execute(
            select(ExchangeRate).where(
                ExchangeRate.household_id == ctx.household_id,
                ExchangeRate.base_currency == base,
                ExchangeRate.quote_currency == quote,
                ExchangeRate.as_of_date == payload.as_of_date,
            )
        )
    ).scalar_one_or_none()
    if rate is None:
        rate = ExchangeRate(
            household_id=ctx.household_id,
            base_currency=base,
            quote_currency=quote,
            rate=payload.rate,
            as_of_date=payload.as_of_date,
            source=payload.source,
            created_by=ctx.user.id,
        )
        ctx.db.add(rate)
        action, old = "fx_rate.create", None
    else:
        action, old = "fx_rate.update", str(rate.rate)
        rate.rate = payload.rate
        rate.source = payload.source
    await ctx.db.flush()
    await ctx.db.refresh(rate)
    await record_household(
        ctx, action=action, details=_rate_details(rate, old=old, new=str(rate.rate))
    )
    return ExchangeRateRead.model_validate(rate)


@router.delete("/exchange-rates/{rate_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_exchange_rate(
    rate_id: uuid.UUID, ctx: RequestContext = Depends(require_household)
) -> Response:
    _require_rate_admin(ctx)
    # Row-level security lets global rows through for writes, so the household filter is the guard.
    rate = (
        await ctx.db.execute(
            select(ExchangeRate).where(
                ExchangeRate.id == rate_id, ExchangeRate.household_id == ctx.household_id
            )
        )
    ).scalar_one_or_none()
    if rate is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="rate not found")
    details = _rate_details(rate, old=str(rate.rate), new=None)
    await ctx.db.delete(rate)
    await ctx.db.flush()
    await record_household(ctx, action="fx_rate.delete", details=details)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
