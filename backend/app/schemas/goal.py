"""Goal DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    target_amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    currency: str = Field(min_length=3, max_length=3)
    target_date: date | None = None
    account_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class GoalUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    target_amount: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=4)
    target_date: date | None = None
    account_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class GoalRead(ORMModel):
    id: uuid.UUID
    name: str
    target_amount: Decimal
    currency: str
    target_date: date | None
    account_id: uuid.UUID | None
    notes: str | None
