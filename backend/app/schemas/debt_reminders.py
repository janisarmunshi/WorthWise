"""Request and response shapes for the reminder levels and wording."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.lending import normalize_contact_email, normalize_phone


class LevelIn(BaseModel):
    start_days: int = Field(ge=0, le=365)
    every_days: int | None = Field(default=None, ge=1, le=90)
    max_count: int | None = Field(default=None, ge=1, le=20)
    subject: str | None = Field(default=None, max_length=150)
    body: str | None = Field(default=None, max_length=4000)


class SettingsIn(BaseModel):
    heads_up: bool
    levels: list[LevelIn] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def _climb(self) -> "SettingsIn":
        for i in (1, 2, 3):
            if self.levels[i].every_days is None:
                raise ValueError(f"level {i} needs a repeat interval")
        for i in (2, 3):
            if self.levels[i].start_days <= self.levels[i - 1].start_days:
                raise ValueError("each level must start later than the one before it")
        return self


class LevelOut(BaseModel):
    number: int
    start_days: int
    every_days: int | None
    max_count: int | None
    subject: str
    body: str
    is_default_wording: bool


class SettingsOut(BaseModel):
    heads_up: bool
    saved: bool
    levels: list[LevelOut]


class PreviewIn(BaseModel):
    level: int = Field(ge=0, le=3)
    subject: str | None = Field(default=None, max_length=150)
    body: str | None = Field(default=None, max_length=4000)


class PreviewOut(BaseModel):
    subject: str
    body: str
    your_name: str


class DebtorIn(BaseModel):
    """The reminder setup of one receivable account."""

    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    enabled: bool = False
    term_days: int = Field(default=0, ge=0, le=365)
    owed_since: date | None = None
    hold: bool = False
    raised_level: int | None = Field(default=None, ge=1, le=3)
    paused_until: date | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("enter the name the reminders greet")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        return normalize_contact_email(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @model_validator(mode="after")
    def _needs_email(self) -> DebtorIn:
        if self.enabled and not self.email:
            raise ValueError("switching reminders on needs the person's email")
        return self


class HistoryItem(BaseModel):
    at: datetime
    level: int | None
    label: str
    channel: str
    status: str


class DebtorRead(BaseModel):
    account_id: uuid.UUID
    is_loan: bool
    name: str
    email: str | None
    phone: str | None
    whatsapp_agreed: bool
    enabled: bool
    term_days: int
    owed_since: date | None
    hold: bool
    raised_level: int | None
    paused_until: date | None
    level: int | None
    why: str
    next_on: date | None
    ended: bool
    stopped: bool
    owed: Decimal | None  # None: entries in more than one currency
    currency: str | None
    history: list[HistoryItem]
