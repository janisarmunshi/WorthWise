"""Transaction import DTOs (CSV, Phase 4)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class ImportPreviewRow(BaseModel):
    row_number: int
    date: date
    amount: Decimal
    payee_name: str
    notes: str | None
    account_id: uuid.UUID | None  # suggested by rules; the user may override before confirming


class ImportPreviewResponse(BaseModel):
    project_id: uuid.UUID
    source_account_id: uuid.UUID
    currency: str
    rows: list[ImportPreviewRow]


class ImportConfirmRow(BaseModel):
    date: date
    amount: Decimal
    payee_name: str
    notes: str | None = None
    account_id: uuid.UUID = Field(description="the expense/income account this row posts against")


class ImportConfirmRequest(BaseModel):
    project_id: uuid.UUID
    source_account_id: uuid.UUID = Field(description="the asset/liability account the CSV came from")
    currency: str = Field(min_length=3, max_length=3)
    rows: list[ImportConfirmRow]


class ImportConfirmResponse(BaseModel):
    created_count: int
