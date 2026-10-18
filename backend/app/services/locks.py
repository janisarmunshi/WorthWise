"""Household lock date: no entry may be dated on or before it."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.household import Household


async def get_lock_date(db: AsyncSession, *, household_id: uuid.UUID) -> date | None:
    return (
        await db.execute(select(Household.lock_date).where(Household.id == household_id))
    ).scalar_one_or_none()


def assert_unlocked(lock_date: date | None, *dates: date) -> None:
    if lock_date is None:
        return
    if any(d <= lock_date for d in dates):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"books are locked up to {lock_date.isoformat()}",
        )
