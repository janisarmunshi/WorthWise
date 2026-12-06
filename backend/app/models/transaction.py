"""Transactions and their lines.

WorthWise is double-entry under the hood: a posted transaction's debit lines must equal its credit
lines (validated in ``app.services.ledger``). Each line additionally carries the **primary /
shadow** amount split:

* ``amount``         — the total line amount in the transaction currency.
* ``primary_amount`` — the portion visible to anyone with access to the project.
* ``shadow_amount``  — the portion hidden from members lacking ``transaction.view_shadow`` +
  ``can_view_shadow`` on that project.

A DB check constraint enforces ``primary_amount + shadow_amount = amount``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import EntryDirection, SplitMode, TransactionStatus


class Transaction(Base, UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "transaction"

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Free-text fallback for rows with no matched payee, and for historical data. New
    # transactions prefer ``payee_id`` once a payee is matched/created (see app.models.payee) —
    # rules need a stable ID to match/rename against, which free text can't provide.
    counterparty: Mapped[str | None] = mapped_column(String(200), nullable=True)
    payee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("payee.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reference_no: Mapped[str | None] = mapped_column(String(100), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    # Rate from ``currency`` to the project currency, taken from the rates table when the entry
    # was posted and kept from then on. Empty for drafts, same-currency and older entries.
    project_rate: Mapped[Decimal | None] = mapped_column(Numeric(30, 16), nullable=True)
    # The recurring entry this one was made from, and the due date it stands for (unique per entry).
    recurring_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("recurring_entry.id", ondelete="SET NULL"), nullable=True
    )
    recurring_due: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Unused legacy pointer; reports use ``project_rate``.
    fx_rate_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("exchange_rate.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[TransactionStatus] = mapped_column(
        Enum(TransactionStatus, name="transaction_status"),
        default=TransactionStatus.draft,
        nullable=False,
        index=True,
    )
    entered_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="SET NULL"),
        nullable=True,
    )
    attachment_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    attachment_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attachment_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Correct = void the original and post a replacement; Reverse = post a mirror entry.
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transaction.id", ondelete="SET NULL"), nullable=True
    )
    reversal_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transaction.id", ondelete="SET NULL"), nullable=True
    )
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    void_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_opening: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    # An occurrence of a recurring entry exists once, whatever happens to the entry made from it.
    __table_args__ = (
        Index(
            "uq_transaction_recurring_occurrence",
            "recurring_entry_id",
            "recurring_due",
            unique=True,
            postgresql_where=text("recurring_entry_id IS NOT NULL"),
        ),
    )

    lines: Mapped[list[TransactionLine]] = relationship(
        back_populates="transaction",
        cascade="all, delete-orphan",
        order_by="TransactionLine.sort_order",
    )


class TransactionLine(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "transaction_line"
    __table_args__ = (
        CheckConstraint(
            "primary_amount + shadow_amount = amount",
            name="split_sums_to_amount",
        ),
        CheckConstraint(
            "amount >= 0 AND primary_amount >= 0 AND shadow_amount >= 0",
            name="amounts_non_negative",
        ),
    )

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("transaction.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    direction: Mapped[EntryDirection] = mapped_column(
        Enum(EntryDirection, name="entry_direction"),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    split_mode: Mapped[SplitMode] = mapped_column(
        Enum(SplitMode, name="split_mode"),
        default=SplitMode.none,
        nullable=False,
    )
    primary_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    shadow_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0, nullable=False)
    memo: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(default=0, nullable=False)
    # the reconciliation this line was ticked off in (reconciled once that pass is completed)
    reconciliation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("reconciliation.id", ondelete="SET NULL"), nullable=True, index=True
    )

    transaction: Mapped[Transaction] = relationship(back_populates="lines")
