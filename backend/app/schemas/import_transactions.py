"""Transaction import DTOs (CSV, Phase 4)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.statement_layout import OtherLine, SuggestedLayout, Totals


class ImportPreviewRow(BaseModel):
    row_number: int
    date: date
    amount: Decimal
    payee_name: str
    notes: str | None
    account_id: uuid.UUID | None  # suggested by rules; the user may override before confirming
    reference_no: str | None = None  # the bank's own id for the line, when the file has one
    # an entry with the same date, amount and direction (or the same bank id) is already in the books
    duplicate: bool = False


class ImportPreviewResponse(BaseModel):
    project_id: uuid.UUID
    source_account_id: uuid.UUID
    currency: str
    format: str = "csv"
    rows: list[ImportPreviewRow]
    # PDF statements: lines that start with a date but could not be read, shown so nothing is lost
    unread_lines: list[str] = Field(default_factory=list)
    # PDF statements: the lines that carry an amount but are not transactions (the summary box), with
    # where each word sits, for teaching a layout; never stored
    other_lines: list[OtherLine] = Field(default_factory=list)
    # the statement's own totals checked against the rows read, with the card's (or the chosen) layout
    totals: Totals | None = None
    # layouts whose labels are all on this statement, when no layout was used (own first, at most 3)
    suggested_layouts: list[SuggestedLayout] = Field(default_factory=list)


class ImportConfirmRow(BaseModel):
    date: date
    amount: Decimal
    payee_name: str
    notes: str | None = None
    reference_no: str | None = Field(default=None, max_length=100)
    account_id: uuid.UUID = Field(description="the expense/income account this row posts against")


class ImportConfirmRequest(BaseModel):
    project_id: uuid.UUID
    source_account_id: uuid.UUID = Field(description="the asset/liability account the CSV came from")
    currency: str = Field(min_length=3, max_length=3)
    rows: list[ImportConfirmRow] = Field(max_length=5000)  # same cap as the preview (MAX_IMPORT_ROWS)


class ImportConfirmResponse(BaseModel):
    created_count: int
