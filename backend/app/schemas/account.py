"""Chart-of-accounts DTOs."""

from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import AccountType, NormalBalance
from app.schemas.common import ORMModel


class AccountCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    type: AccountType
    subtype: str | None = Field(default=None, max_length=80)
    parent_account_id: uuid.UUID | None = None
    normal_balance: NormalBalance
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    opening_balance: Decimal = Field(default=Decimal("0"))


class AccountUpdate(BaseModel):
    """Partial update. ``code``/``type``/``normal_balance`` are intentionally not editable —
    changing the accounting nature of an account with existing transactions would silently
    corrupt every past balance and report.
    """

    name: str | None = Field(default=None, min_length=1, max_length=200)
    subtype: str | None = Field(default=None, max_length=80)
    parent_account_id: uuid.UUID | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_active: bool | None = None
    opening_balance: Decimal | None = None


class AccountRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    code: str
    name: str
    type: AccountType
    subtype: str | None
    parent_account_id: uuid.UUID | None
    normal_balance: NormalBalance
    currency: str | None
    is_active: bool
    system_locked: bool
    opening_balance: Decimal
    current_balance: Decimal = Decimal("0")
