"""Household DTOs."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class HouseholdCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    # Required — there is no system-wide default currency.
    base_currency: str = Field(min_length=3, max_length=3)


class HouseholdRead(ORMModel):
    id: uuid.UUID
    name: str
    owner_user_id: uuid.UUID
    base_currency: str
