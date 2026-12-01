"""Chart-of-accounts DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import AccountType, NormalBalance
from app.schemas.common import ORMModel


class AccountCreate(BaseModel):
    # ``code`` is assigned by the server when omitted. With a parent, ``type`` and
    # ``normal_balance`` are taken from the parent and ignored if sent.
    code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    type: AccountType | None = None
    subtype: str | None = Field(default=None, max_length=80)
    parent_account_id: uuid.UUID | None = None
    normal_balance: NormalBalance | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_cash: bool = False  # "cash or bank"; asset accounts only
    # A non-zero opening balance posts an opening entry against 3100 Opening Balance, dated
    # ``opening_as_of`` (default today) in ``opening_project_id`` (default the oldest active one).
    opening_balance: Decimal = Field(default=Decimal("0"))
    opening_as_of: date | None = None
    opening_project_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _top_level_needs_type(self) -> "AccountCreate":
        if self.parent_account_id is None and self.type is None:
            raise ValueError("type is required for a top-level account")
        return self


class AccountUpdate(BaseModel):
    """Partial update. ``code``/``type``/``normal_balance`` are intentionally not editable —
    changing the accounting nature of an account with existing transactions would silently
    corrupt every past balance and report.
    """

    # Unknown fields (notably code, type, normal_balance) are refused with a 422 instead of being
    # silently ignored, so a client never believes it changed something it could not.
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    subtype: str | None = Field(default=None, max_length=80)
    parent_account_id: uuid.UUID | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_active: bool | None = None
    is_cash: bool | None = None
    # Changing the opening balance voids the current opening entry and posts a replacement, which
    # keeps the old date and project unless these are given.
    opening_balance: Decimal | None = None
    opening_as_of: date | None = None
    opening_project_id: uuid.UUID | None = None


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
    # Signed amount of the current opening entry (normal side positive), or 0; never the column.
    opening_balance: Decimal = Decimal("0")
    # In ``balance_currency``. When the account and its sub-accounts hold several currencies it is
    # the equivalent in the reader's currency (``balance_approx``), or None if a rate is missing
    # (``balance_mixed``).
    current_balance: Decimal | None = Decimal("0")
    balance_currency: str | None = None
    balance_approx: bool = False
    balance_mixed: bool = False
    is_cash: bool = False
    is_heading: bool = False
