"""Current user + preferences."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import RequestContext, get_context
from app.schemas.user import PreferencesUpdate, UserRead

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
