"""Instrument DTOs for nature-specific records such as loans, VPS, domains, assets, subscriptions, and bank accounts."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field


class InstrumentCreate(BaseModel):
    """Create a household-owned instrument record for one project or the household."""

    project_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=50)
    provider: str | None = Field(default=None, max_length=200)
    status: str = Field(default="active", max_length=50)
    currency: str = Field(min_length=3, max_length=3)
    amount: Decimal = Field(default=Decimal("0.00"))
    start_date: str | None = None
    end_date: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class InstrumentRead(BaseModel):
    id: uuid.UUID
    household_id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    kind: str
    provider: str | None
    status: str
    currency: str
    amount: Decimal
    start_date: str | None
    end_date: str | None
    details: dict[str, Any]
