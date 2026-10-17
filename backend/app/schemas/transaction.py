"""Transaction DTOs, including the primary/shadow split input and the redacting serializer.

The split input mirrors ``app.services.ledger.compute_split``:

* ``split_mode = none``     → whole amount is primary.
* ``split_mode = percent``  → ``split_percent`` is the **primary** share (0–100).
* ``split_mode = absolute`` → ``split_primary`` is the explicit primary amount.

On read, lines are redacted for members who cannot view the shadow portion: ``amount`` collapses
to the primary amount, ``shadow_amount`` is ``None``, and ``restricted`` is ``True``.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import EntryDirection, SplitMode, TransactionStatus
from app.schemas.common import ORMModel


class TransactionLineInput(BaseModel):
    account_id: uuid.UUID
    direction: EntryDirection
    amount: Decimal = Field(ge=0)
    split_mode: SplitMode = SplitMode.none
    # primary share as a percentage (0–100), used when split_mode == percent
    split_percent: Decimal | None = Field(default=None, ge=0, le=100)
    # explicit primary amount, used when split_mode == absolute
    split_primary: Decimal | None = Field(default=None, ge=0)
    memo: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _check_split_inputs(self) -> TransactionLineInput:
        if self.split_mode is SplitMode.percent and self.split_percent is None:
            raise ValueError("split_percent is required when split_mode is 'percent'")
        if self.split_mode is SplitMode.absolute and self.split_primary is None:
            raise ValueError("split_primary is required when split_mode is 'absolute'")
        return self


class TransactionCreate(BaseModel):
    project_id: uuid.UUID
    date: date
    currency: str = Field(min_length=3, max_length=3)
    description: str | None = None
    counterparty: str | None = Field(default=None, max_length=200)
    reference_no: str | None = Field(default=None, max_length=100)
    status: TransactionStatus = TransactionStatus.draft
    lines: list[TransactionLineInput] = Field(min_length=2)


class TransactionLineRead(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    direction: EntryDirection
    amount: Decimal
    split_mode: SplitMode
    primary_amount: Decimal
    shadow_amount: Decimal | None
    restricted: bool
    memo: str | None

    @classmethod
    def from_line(cls, line, *, can_view_shadow: bool) -> TransactionLineRead:
        """Serialize an ORM line, redacting the shadow portion when not permitted."""
        if can_view_shadow:
            return cls(
                id=line.id,
                account_id=line.account_id,
                direction=line.direction,
                amount=line.amount,
                split_mode=line.split_mode,
                primary_amount=line.primary_amount,
                shadow_amount=line.shadow_amount,
                restricted=False,
                memo=line.memo,
            )
        # Redacted view: collapse to the primary figure; never expose that a split exists beyond
        # the ``restricted`` flag.
        return cls(
            id=line.id,
            account_id=line.account_id,
            direction=line.direction,
            amount=line.primary_amount,
            split_mode=SplitMode.none,
            primary_amount=line.primary_amount,
            shadow_amount=None,
            restricted=True,
            memo=line.memo,
        )


class TransactionRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    project_id: uuid.UUID
    date: date
    description: str | None
    counterparty: str | None
    reference_no: str | None
    currency: str
    status: TransactionStatus
    lines: list[TransactionLineRead]

    @classmethod
    def from_transaction(cls, txn, *, can_view_shadow: bool) -> TransactionRead:
        return cls(
            id=txn.id,
            household_id=txn.household_id,
            project_id=txn.project_id,
            date=txn.date,
            description=txn.description,
            counterparty=txn.counterparty,
            reference_no=txn.reference_no,
            currency=txn.currency,
            status=txn.status,
            lines=[
                TransactionLineRead.from_line(ln, can_view_shadow=can_view_shadow)
                for ln in txn.lines
            ],
        )
