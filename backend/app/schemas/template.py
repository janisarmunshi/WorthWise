"""Transaction template DTOs. Lines never carry shadow/split fields (extra is forbidden)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import EntryDirection
from app.schemas.common import ORMModel


class TemplateLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    direction: EntryDirection
    amount: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=4)
    memo: str | None = Field(default=None, max_length=500)


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    project_id: uuid.UUID | None = None
    description: str | None = None
    payee_id: uuid.UUID | None = None
    lines: list[TemplateLine] = Field(min_length=1)


class TemplateUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: uuid.UUID | None = None
    description: str | None = None
    payee_id: uuid.UUID | None = None
    lines: list[TemplateLine] | None = Field(default=None, min_length=1)


class TemplateRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    description: str | None
    payee_id: uuid.UUID | None
    lines: list[TemplateLine]
