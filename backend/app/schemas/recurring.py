"""Recurring entry DTOs: the entry (as in a template) plus its schedule."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.template import TemplateLine

Frequency = Literal["daily", "weekly", "monthly", "yearly"]
Mode = Literal["post", "draft"]
Kind = Literal["general", "subscription", "bill", "salary", "rent"]


class RecurringIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    project_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    description: str | None = None
    notes: str | None = None
    payee_id: uuid.UUID | None = None
    lines: list[TemplateLine] = Field(min_length=2)
    mode: Mode = "post"
    kind: Kind = "general"
    frequency: Frequency
    interval: int = Field(default=1, ge=1, le=366)
    start_date: date
    end_date: date | None = None
    max_count: int | None = Field(default=None, ge=1, le=10000)
    # a subscription's "Assigned to" (ignored for other kinds)
    assignee_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _dates(self) -> RecurringIn:
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("the end date is before the start date")
        return self


class RecurringUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: uuid.UUID | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    description: str | None = None
    notes: str | None = None
    payee_id: uuid.UUID | None = None
    lines: list[TemplateLine] | None = Field(default=None, min_length=2)
    mode: Mode | None = None
    kind: Kind | None = None
    frequency: Frequency | None = None
    interval: int | None = Field(default=None, ge=1, le=366)
    start_date: date | None = None
    end_date: date | None = None
    max_count: int | None = Field(default=None, ge=1, le=10000)
    active: bool | None = None
    assignee_id: uuid.UUID | None = None  # left out: unchanged; null: nobody


class RecurringRead(BaseModel):
    id: uuid.UUID
    name: str
    project_id: uuid.UUID
    currency: str
    description: str | None
    notes: str | None
    payee_id: uuid.UUID | None
    lines: list[TemplateLine]
    mode: Mode
    kind: Kind = "general"
    frequency: Frequency
    interval: int
    next_index: int = 0
    start_date: date
    end_date: date | None
    max_count: int | None
    active: bool
    next_due: date | None
    last_due: date | None
    generated_count: int
    last_run_at: datetime | None
    last_error: str | None
    # the next few dates, so the schedule can be checked at a glance
    upcoming: list[date]
    # "active", "paused", "finished" or "attention" (the next entry could not be made)
    status: str
    # a subscription's "Assigned to"; has_access is false once they can no longer see it
    assignee_id: uuid.UUID | None = None
    assignee_name: str | None = None
    assignee_has_access: bool = False


class RunResult(BaseModel):
    created: int = 0
    drafted: int = 0
    failed: int = 0
