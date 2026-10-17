"""User + preferences DTOs."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class UserRead(ORMModel):
    id: uuid.UUID
    email: str | None
    phone: str | None
    display_name: str | None
    avatar_url: str | None
    default_household_id: uuid.UUID | None
    default_project_id: uuid.UUID | None
    default_currency: str | None
    locale: str | None
    time_zone: str | None
    enter_as_tab: bool


class PreferencesUpdate(BaseModel):
    default_project_id: uuid.UUID | None = None
    default_currency: str | None = Field(default=None, min_length=3, max_length=3)
    locale: str | None = None
    time_zone: str | None = None
    enter_as_tab: bool | None = None
