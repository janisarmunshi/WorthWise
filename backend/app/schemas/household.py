"""Household DTOs."""

from __future__ import annotations

import uuid

from app.schemas.common import ORMModel


class HouseholdRead(ORMModel):
    id: uuid.UUID
    name: str
    owner_user_id: uuid.UUID
    base_currency: str | None
