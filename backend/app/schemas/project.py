"""Project DTOs."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    color: str | None = Field(default=None, max_length=16)
    icon: str | None = Field(default=None, max_length=64)
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    sort_order: int = 0


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    color: str | None = Field(default=None, max_length=16)
    icon: str | None = Field(default=None, max_length=64)
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_archived: bool | None = None
    sort_order: int | None = None


class ProjectRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    name: str
    description: str | None
    color: str | None
    icon: str | None
    base_currency: str | None
    is_archived: bool
    sort_order: int
    full_amounts: bool = False  # fails closed; set per caller by the projects API
    can_write: bool = False  # fails closed; whether the caller may add to it (editor or above)
