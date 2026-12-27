"""Chart-of-accounts DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import AccountType, NormalBalance
from app.schemas.common import ORMModel


class AccountDetails(BaseModel):
    """What a bank, card or wallet account needs beyond the ledger. A full account or card number
    is never kept: only a masked one such as ``XXXX1234``."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["bank", "card", "wallet", "cash"] | None = None
    bank_name: str | None = Field(default=None, max_length=120)
    masked_number: str | None = Field(default=None, max_length=24)
    ifsc: str | None = Field(default=None, max_length=11)
    # credit cards: the day of the month the statement is cut and the payment falls due
    statement_day: int | None = Field(default=None, ge=1, le=31)
    due_day: int | None = Field(default=None, ge=1, le=31)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=4)
    # the share of the balance that must be paid at least, to estimate the minimum due
    min_due_percent: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)

    @field_validator("masked_number")
    @classmethod
    def _masked_only(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip()
        if re.search(r"\d{5,}", v):
            raise ValueError("keep only the last 4 digits, for example XXXX1234: CountPanda does not store full numbers")
        return v

    @field_validator("ifsc")
    @classmethod
    def _ifsc(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().upper()
        if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", v):
            raise ValueError("an IFSC code is 4 letters, a 0, then 6 letters or digits, for example HDFC0001234")
        return v


def details_json(details: "AccountDetails | None") -> dict | None:
    """The stored form: only what was filled in, with numbers as text."""
    if details is None:
        return None
    out = details.model_dump(mode="json", exclude_none=True)
    return out or None


class AccountCreate(BaseModel):
    # ``code`` is assigned by the server when omitted. With a parent, ``type`` and
    # ``normal_balance`` are taken from the parent and ignored if sent.
    code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    type: AccountType | None = None
    subtype: str | None = Field(default=None, max_length=80)
    parent_account_id: uuid.UUID | None = None
    # Instead of a parent: file it under a standard heading, found by the server (people who can't
    # open every project don't see codes, so the app can't look the heading up itself).
    under: Literal["loans", "loan_interest"] | None = None
    normal_balance: NormalBalance | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_cash: bool = False  # "cash or bank"; asset accounts only
    details: AccountDetails | None = None
    # A non-zero opening balance posts an opening entry against 3100 Opening Balance, dated
    # ``opening_as_of`` (default today) in ``opening_project_id`` (default the oldest active one).
    opening_balance: Decimal = Field(default=Decimal("0"))
    opening_as_of: date | None = None
    opening_project_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _top_level_needs_type(self) -> "AccountCreate":
        if self.under is not None:
            if self.parent_account_id is not None:
                raise ValueError("give under or parent_account_id, not both")
            # used if the heading has been removed
            self.type = self.type or (AccountType.liability if self.under == "loans" else AccountType.expense)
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
    details: AccountDetails | None = None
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
    system_key: str | None = None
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
    details: AccountDetails | None = None
    # a card's saved statement password: only whether one is saved, never the value
    has_statement_password: bool = False
    # the card's statement layout (own or shared); not in the layouts list means it was withdrawn
    statement_layout_id: uuid.UUID | None = None


class StatementPasswordIn(BaseModel):
    """A card statement's password, to be saved encrypted (write-only: never returned)."""

    password: str = Field(min_length=1, max_length=200)
