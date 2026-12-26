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
from datetime import date, datetime
from datetime import date as Date  # alias: a field named ``date`` shadows the type in class bodies
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    notes: str | None = None
    payee_id: uuid.UUID | None = None
    status: TransactionStatus = TransactionStatus.draft
    lines: list[TransactionLineInput] = Field(min_length=2)
    # received or paid in advance: any day of the month the income or spending belongs to
    advance_month: date | None = None


class TransactionUpdate(BaseModel):
    """Draft edit: every field optional; ``lines`` (when given) replaces all lines."""

    project_id: uuid.UUID | None = None
    date: Date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    description: str | None = None
    counterparty: str | None = Field(default=None, max_length=200)
    reference_no: str | None = Field(default=None, max_length=100)
    notes: str | None = None
    payee_id: uuid.UUID | None = None
    lines: list[TransactionLineInput] | None = Field(default=None, min_length=2)
    advance_month: Date | None = None


class TransferSide(BaseModel):
    model_config = ConfigDict(extra="forbid")  # no secondary part: it is refused, never ignored

    project_id: uuid.UUID
    account_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4, allow_inf_nan=False)


class CurrencyTransferCreate(BaseModel):
    """Money that leaves in one currency and arrives in another (always posted).

    ``fee`` is on top of ``sent.amount``, in the sending currency.
    """

    model_config = ConfigDict(extra="forbid")

    date: Date
    description: str | None = None
    notes: str | None = None
    reference_no: str | None = Field(default=None, max_length=100)
    payee_id: uuid.UUID | None = None
    sent: TransferSide
    arrived: TransferSide
    fee: Decimal = Field(
        default=Decimal(0), ge=0, max_digits=20, decimal_places=4, allow_inf_nan=False
    )


class VoidBody(BaseModel):
    reason: str = Field(min_length=1, max_length=200)


class ReverseBody(BaseModel):
    date: Date | None = None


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
    notes: str | None = None
    payee_id: uuid.UUID | None = None
    payee_name: str | None = None
    replaces_id: uuid.UUID | None = None
    reversal_of_id: uuid.UUID | None = None
    replaced_by_id: uuid.UUID | None = None
    reversed_by_id: uuid.UUID | None = None
    voided_at: datetime | None = None
    void_reason: str | None = None
    is_opening: bool = False
    recurring_entry_id: uuid.UUID | None = None
    # half of a transfer between currencies; the other half's id only if the reader may open it
    is_transfer: bool = False
    transfer_other_id: uuid.UUID | None = None
    # whether the reader may void, reverse or correct it: that takes rights on both projects
    transfer_can_change: bool = False
    attachment_name: str | None = None
    has_attachment: bool = False
    # an advance: its month ("YYYY-MM"), its clearing entry, and per line the income or spending
    # account an advance line stands for; a clearing entry: the advance it came from
    advance_month: str | None = None
    advance_entry_id: uuid.UUID | None = None
    advance_source_accounts: list[uuid.UUID | None] = []
    advance_of_id: uuid.UUID | None = None
    advance_of_date: date | None = None
    lines: list[TransactionLineRead]

    @classmethod
    def from_transaction(
        cls,
        txn,
        *,
        can_view_shadow: bool,
        payee_name: str | None = None,
        replaced_by_id: uuid.UUID | None = None,
        reversed_by_id: uuid.UUID | None = None,
        transfer_other: tuple[uuid.UUID, bool] | None = None,
        advance: tuple[uuid.UUID, list[uuid.UUID | None]] | None = None,
        advance_of_date: date | None = None,
    ) -> TransactionRead:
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
            notes=txn.notes,
            payee_id=txn.payee_id,
            payee_name=payee_name,
            replaces_id=txn.replaces_id,
            reversal_of_id=txn.reversal_of_id,
            replaced_by_id=replaced_by_id,
            reversed_by_id=reversed_by_id,
            voided_at=txn.voided_at,
            void_reason=txn.void_reason,
            is_opening=txn.is_opening,
            recurring_entry_id=txn.recurring_entry_id,
            is_transfer=txn.transfer_id is not None,
            transfer_other_id=transfer_other[0] if transfer_other else None,
            transfer_can_change=bool(transfer_other and transfer_other[1]),
            attachment_name=txn.attachment_name,
            has_attachment=bool(txn.attachment_url),
            advance_month=txn.advance_month.strftime("%Y-%m") if txn.advance_month else None,
            advance_entry_id=advance[0] if advance else None,
            advance_source_accounts=advance[1] if advance else [],
            advance_of_id=txn.advance_of_id,
            advance_of_date=advance_of_date,
            lines=[
                TransactionLineRead.from_line(ln, can_view_shadow=can_view_shadow)
                for ln in txn.lines
            ],
        )


class CurrencyTransferRead(BaseModel):
    sent: TransactionRead
    arrived: TransactionRead


class TransactionHistoryEntry(BaseModel):
    action: str
    actor_sub: str
    created_at: datetime
    details: dict | None
