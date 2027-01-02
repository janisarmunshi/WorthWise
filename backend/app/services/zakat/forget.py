"""Removing a person's Zakat records: "delete all my Zakat data" in one organization, and account deletion in all."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select, union

from app.core import db as core_db
from app.models.household import Household
from app.models.zakat import ZakatAudit, ZakatCard, ZakatSettings

ZAKAT_TABLES = (ZakatCard, ZakatSettings, ZakatAudit)


async def delete_rows(session, household_id: uuid.UUID, user_id: uuid.UUID) -> int:
    """Delete the person's settings, cards and audit rows in one organization; returns how many went."""
    gone = 0
    for model in ZAKAT_TABLES:
        result = await session.execute(delete(model).where(model.household_id == household_id, model.user_id == user_id))
        gone += result.rowcount or 0
    return gone


async def forget_person(user_id: uuid.UUID) -> int:
    """An account was deleted: remove their Zakat records in every organization. Returns how many rows went."""
    from app.services.nominees import scoped_session

    found = union(*(select(m.household_id).where(m.user_id == user_id) for m in ZAKAT_TABLES)).subquery()
    async with core_db.system_session() as s:
        households = (await s.execute(
            select(Household.id, Household.owner_user_id).where(Household.id.in_(select(found.c.household_id)))
        )).all()
    gone = 0
    for household_id, owner_id in households:
        session = await scoped_session(household_id, owner_id)
        try:
            gone += await delete_rows(session, household_id, user_id)
            await session.commit()
        finally:
            await session.close()
    return gone
