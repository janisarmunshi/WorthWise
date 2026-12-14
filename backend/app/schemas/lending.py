"""Money-lent DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Amount = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=4)


class LendingIn(BaseModel):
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


class LendingUpdate(BaseModel):
    due_on: date | None = None
    interest_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=6, decimal_places=3)
    notes: str | None = Field(default=None, max_length=1000)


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


class LendingDetail(LendingRead):
    entries: list[LendingEntryRead]
