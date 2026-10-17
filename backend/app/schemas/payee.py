"""Payee DTOs."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class PayeeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class PayeeRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    name: str
    rule_id: uuid.UUID | None
