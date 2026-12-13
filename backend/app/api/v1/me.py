"""Current user + preferences."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import RequestContext, get_context, require_household
from app.schemas.user import PreferencesUpdate, UserRead
from app.services.currencies import assert_known_currency

router = APIRouter(tags=["me"])


@router.get("/me", response_model=UserRead)
async def read_me(ctx: RequestContext = Depends(get_context)) -> UserRead:
    return UserRead.model_validate(ctx.user)


@router.patch("/me/preferences", response_model=UserRead)
async def update_preferences(
    payload: PreferencesUpdate,
    ctx: RequestContext = Depends(get_context),
) -> UserRead:
    data = payload.model_dump(exclude_unset=True)
    if "default_currency" in data and data["default_currency"]:
        data["default_currency"] = data["default_currency"].upper()
    for field, value in data.items():
        setattr(ctx.user, field, value)
    await ctx.db.flush()
    return UserRead.model_validate(ctx.user)


class ReportCurrencyBody(BaseModel):
    currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.put("/me/report-currency")
async def set_report_currency(
    body: ReportCurrencyBody, ctx: RequestContext = Depends(require_household)
) -> dict[str, str | None]:
    """The currency this member reads reports in; ``null`` follows the organisation's."""
    if ctx.member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="acting-as has no member preferences",
        )
    code = await assert_known_currency(ctx.db, body.currency) if body.currency else None
    ctx.member.report_currency = code
    await ctx.db.flush()
    return {"currency": code}


class SignupSource(BaseModel):
    source: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")


@router.post("/me/signup-source", status_code=status.HTTP_204_NO_CONTENT)
async def record_signup_source(
    body: SignupSource, ctx: RequestContext = Depends(get_context)
) -> None:
    """Remember the link a new person signed up from. First touch wins; only in their first day."""
    from datetime import UTC, datetime, timedelta

    user = ctx.user
    if user.signup_source is None and user.created_at >= datetime.now(UTC) - timedelta(days=1):
        user.signup_source = body.source.lower()
        await ctx.db.flush()
