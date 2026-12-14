"""Money-lent DTOs."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import normalize_email as _normalize_email

PHONE_RE = re.compile(r"^\+[0-9]{8,15}$")


def normalize_phone(v: str | None) -> str | None:
    """E.164: strip spaces, dashes and brackets; empty is none; anything else needs a + and 8 to 15 digits."""
    if v is None:
        return None
    v = re.sub(r"[\s\-()]", "", v)
    if not v:
        return None
    if not PHONE_RE.match(v):
        raise ValueError("enter the mobile number with its country code, starting with +")
    return v


def normalize_contact_email(v: str | None) -> str | None:
    """The shared email rule; empty means no email."""
    if v is None or not v.strip():
        return None
    return _normalize_email(v)


class _Contacts(BaseModel):
    @field_validator("contact_phone", check_fields=False)
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @field_validator("contact_email", check_fields=False)
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        return normalize_contact_email(v)

    @field_validator("reminder_mode", check_fields=False)
    @classmethod
    def _mode(cls, v: str | None) -> str | None:
        if v is None:
            raise ValueError("choose how reminders are sent")
        return v

Amount = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=4)


class LendingIn(_Contacts):
    person: str = Field(min_length=1, max_length=200)
    project_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    lent_on: date
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    # the account the money left from
    pay_account_id: uuid.UUID
    due_on: date | None = None
    interest_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=6, decimal_places=3)
    notes: str | None = Field(default=None, max_length=1000)
    contact_phone: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=320)
    reminder_mode: Literal["off", "manual", "auto"] = "manual"


class LendingUpdate(_Contacts):
    due_on: date | None = None
    interest_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=6, decimal_places=3)
    notes: str | None = Field(default=None, max_length=1000)
    contact_phone: str | None = Field(default=None, max_length=40)
    contact_email: str | None = Field(default=None, max_length=320)
    reminder_mode: Literal["off", "manual", "auto"] | None = None


class LendingEntryIn(BaseModel):
    kind: Literal["lend", "repay", "write_off"]
    on: date
    principal: Decimal = Amount
    interest: Decimal = Amount
    pay_account_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=300)


class LendingEntryRead(BaseModel):
    id: uuid.UUID
    on: date
    kind: str
    principal: Decimal
    interest: Decimal
    note: str | None
    transaction_id: uuid.UUID | None


class LendingRead(BaseModel):
    id: uuid.UUID
    person: str
    project_id: uuid.UUID
    account_id: uuid.UUID
    currency: str
    lent_on: date
    due_on: date | None
    interest_rate: Decimal | None
    notes: str | None
    lent: Decimal
    repaid: Decimal
    written_off: Decimal
    interest_received: Decimal
    outstanding: Decimal
    closed: bool
    overdue: bool
    last_activity: date
    contact_phone: str | None = None
    contact_email: str | None = None
    reminder_mode: str = "manual"
    stopped: bool = False
    stopped_on: date | None = None
    whatsapp_agreed: bool = False
    whatsapp_available: bool = False
    # the next automatic email, only while automatic reminders can run
    next_reminder_on: date | None = None


class LendingDocumentRead(BaseModel):
    id: uuid.UUID
    name: str
    content_type: str
    size: int
    created_at: datetime


class ReminderRead(BaseModel):
    id: uuid.UUID
    channel: str
    how: str
    stage: str
    overdue_number: int | None
    status: str
    created_at: datetime


class PreparedIn(BaseModel):
    channel: Literal["email", "whatsapp"]


class PreparedOut(BaseModel):
    subject: str
    text: str


class LendingDetail(LendingRead):
    entries: list[LendingEntryRead]
    documents: list[LendingDocumentRead] = []
    reminders: list[ReminderRead] = []
