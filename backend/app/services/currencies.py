"""Currency codes: validation against the catalog, and the organisation's own currency."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db as core_db
from app.models.currency import Currency
from app.models.household import Household

NO_ORG_CURRENCY = "choose the organisation's currency first"


async def assert_known_currency(db: AsyncSession, code: str) -> str:
    """``code`` upper-cased, or 422 when it is not in the currency catalog."""
    upper = code.upper()
    found = (await db.execute(select(Currency.code).where(Currency.code == upper))).scalar_one_or_none()
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"unknown currency '{upper}'"
        )
    return upper


@dataclass(frozen=True)
class HouseholdSettings:
    base_currency: str | None
    fiscal_year_start_month: int | None
    name: str


async def household_settings(db: AsyncSession, household_id: uuid.UUID) -> HouseholdSettings:
    """The organisation's reporting settings.

    Row-level security hides the ``household`` row from a product admin acting-as (they are not a
    member), so that one case reads it through the system connection. ``household_id`` comes from
    the already-authorised request context.
    """
    stmt = select(
        Household.base_currency, Household.fiscal_year_start_month, Household.name
    ).where(Household.id == household_id)
    row = (await db.execute(stmt)).first()
    if row is None:
        async with core_db.system_session() as system:
            row = (await system.execute(stmt)).first()
    return HouseholdSettings(base_currency=row[0], fiscal_year_start_month=row[1], name=row[2])


async def household_currency(db: AsyncSession, household_id: uuid.UUID) -> str:
    """The organisation's base currency, or 409 while its owner has not chosen one."""
    code = (await household_settings(db, household_id)).base_currency
    if code is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NO_ORG_CURRENCY)
    return code
