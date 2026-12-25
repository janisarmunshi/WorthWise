"""Vault DTOs for CountPanda encrypted credential and secret records."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class VaultCreate(BaseModel):
    """Create a household-owned encrypted vault entry for a project or the household."""

    project_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="credential", min_length=1, max_length=50)
    value: str = Field(min_length=1)
    details: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = Field(default=None, max_length=1000)


class VaultUpdate(BaseModel):
    """Change an entry; a new ``value`` replaces the secret."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: str | None = Field(default=None, min_length=1, max_length=50)
    value: str | None = Field(default=None, min_length=1)
    details: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=1000)


class VaultReveal(BaseModel):
    id: uuid.UUID
    value: str


class VaultRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    kind: str
    value: str
    details: dict[str, Any]
    notes: str | None
