"""Transactions and their lines.

CountPanda is double-entry under the hood: a posted transaction's debit lines must equal its credit
lines (validated in ``app.services.ledger``). Each line additionally carries the **primary /
shadow** amount split:

* ``primary_amount`` — the portion visible to anyone with access to the project (a plain column).
* ``hidden_enc``     — the hidden (shadow) portion, encrypted with the household's data key and
  bound to the line (see ``app.services.hidden_amounts``). NULL means the line has no hidden part.
  Members lacking ``transaction.view_shadow`` + ``can_view_shadow`` on the project never see it.
* ``shadow_amount``  — read-only, instances only: the decrypted hidden portion (``0.0000`` when
  NULL).
* ``amount``         — read-only, instances only: the total, ``primary_amount + shadow_amount``.

Reading ``shadow_amount`` / ``amount`` of a line with a hidden part needs the line key on the
session (``attach_key``); without it they raise ``HiddenAmountError``. Hidden > 0 and the sum are
checked where lines are written (``txn_lifecycle.build_lines``); the database only checks
``primary_amount >= 0`` and that a line without a split has no hidden part.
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


class _LineValue:
    """A read-only value of a loaded line that is not a column.

    On an instance it works like ``property``. On the class it raises, so a query written against
    it (``TransactionLine.amount == x``) fails at once instead of quietly matching nothing.
    """

    def __init__(self, fget) -> None:
        self.fget = fget
        self.__doc__ = fget.__doc__
        self.name = fget.__name__

    def __set_name__(self, owner, name: str) -> None:
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            raise AttributeError(
                f"TransactionLine.{self.name} is not a column; use primary_amount / hidden_enc "
                "(app.services.hidden_amounts sums hidden parts)"
            )
        return self.fget(obj)

    def __set__(self, obj, value) -> None:
        raise AttributeError(f"{self.name} is read-only")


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
    # Both halves of a transfer between currencies carry the same value (services.currency_transfer).
    transfer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # An entry received or paid in advance: the month (its 1st) its income or spending belongs to.
    advance_month: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The clearing entry the app made for an advance points at that advance (services.advance).
    advance_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("transaction.id", ondelete="SET NULL"), nullable=True, index=True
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
        # a transfer has at most one half in each currency
        Index(
            "uq_transaction_transfer_currency",
            "transfer_id",
            "currency",
            unique=True,
            postgresql_where=text("transfer_id IS NOT NULL"),
        ),
        # an advance has at most one live clearing entry, even if it is posted twice at once
        Index(
            "uq_transaction_live_advance",
            "advance_of_id",
            unique=True,
            postgresql_where=text("advance_of_id IS NOT NULL AND status <> 'void' AND deleted_at IS NULL"),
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
        CheckConstraint("primary_amount >= 0", name="amounts_non_negative"),
        CheckConstraint(
            "split_mode <> 'none' OR hidden_enc IS NULL",
            name="hidden_only_when_split",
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
    split_mode: Mapped[SplitMode] = mapped_column(
        Enum(SplitMode, name="split_mode"),
        default=SplitMode.none,
        nullable=False,
    )
    primary_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    # "enc1:" + the encrypted hidden part; NULL = nothing hidden (see the module docstring)
    hidden_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    memo: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sort_order: Mapped[int] = mapped_column(default=0, nullable=False)
    # the reconciliation this line was ticked off in (reconciled once that pass is completed)
    reconciliation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("reconciliation.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    transaction: Mapped[Transaction] = relationship(back_populates="lines")

    # Plain (un-annotated) descriptors, so the mapper leaves them alone.
    @_LineValue
    def shadow_amount(self):
        """The hidden part, decrypted with the session's line key and cached on the instance."""
        stored = self.hidden_enc
        if stored is None:
            return Decimal("0.0000")
        cached = self.__dict__.get(_HIDDEN_CACHE)
        if cached is not None and cached[0] == stored:
            return cached[1]
        from sqlalchemy.orm import object_session

        from app.services.hidden_amounts import open_hidden, session_key

        value = open_hidden(session_key(object_session(self)), self.id, stored)
        self.__dict__[_HIDDEN_CACHE] = (stored, value)
        return value

    @_LineValue
    def amount(self):
        """The line's full amount: visible plus hidden."""
        return self.primary_amount + self.shadow_amount

    def remember_hidden(self, value: Decimal) -> None:
        """Pre-fill the cache for a line just sealed here (no decrypt needed)."""
        if self.hidden_enc is not None:
            self.__dict__[_HIDDEN_CACHE] = (self.hidden_enc, value.quantize(Decimal("0.0001")))


_HIDDEN_CACHE = "_ww_hidden_plain"
