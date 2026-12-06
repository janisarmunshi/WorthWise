"""Reconciliation DTOs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class ReconciliationStart(BaseModel):
    statement_date: date
    statement_balance: Decimal = Field(max_digits=20, decimal_places=4)
    currency: str | None = Field(default=None, min_length=3, max_length=3)


class ReconciliationUpdate(BaseModel):
    statement_date: date | None = None
    statement_balance: Decimal | None = Field(default=None, max_digits=20, decimal_places=4)


class ClearLines(BaseModel):
    line_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    cleared: bool = True


class ReconLine(BaseModel):
    line_id: uuid.UUID
    transaction_id: uuid.UUID
    date: date
    description: str | None
    reference_no: str | None
    # positive raises the account's own balance (money in to a bank, a charge on a card)
    amount: Decimal
    cleared: bool


class ReconciliationRead(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    currency: str
    statement_date: date
    statement_balance: Decimal
    completed_at: datetime | None
    cleared_balance: Decimal
    difference: Decimal
    balanced: bool


class ReconciliationState(BaseModel):
    account_id: uuid.UUID
    currency: str | None
    open: ReconciliationRead | None
    last_completed: ReconciliationRead | None
    lines: list[ReconLine]
    history: list[ReconciliationRead]
