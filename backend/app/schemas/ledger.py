"""Account ledger DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from app.schemas.account import AccountRead


class LedgerEntry(BaseModel):
    transaction_id: uuid.UUID
    date: date
    project_id: uuid.UUID
    description: str | None
    payee_name: str | None
    reference_no: str | None
    account_id: uuid.UUID
    account_name: str
    other_accounts: str
    debit: Decimal
    credit: Decimal
    balance: Decimal
    is_reversal: bool
    is_replacement: bool
    is_opening: bool
    restricted: bool


class LedgerResponse(BaseModel):
    account: AccountRead
    opening_balance: Decimal
    closing_balance: Decimal
    total_debit: Decimal
    total_credit: Decimal
    total_entries: int
    entries: list[LedgerEntry]
