"""Money you lent: to whom, when it is due back, and what has come back.

Each loan has its own receivable account (under Receivables). Lending posts money out of a bank or cash
account into it; a repayment brings the principal back and any interest as income; writing off what will
not come back moves it to an expense. What is still owed is the receivable's balance, worked out here
from the entries.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Integer, Numeric, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

LEND, REPAY, WRITE_OFF = "lend", "repay", "write_off"
ENTRY_KINDS = (LEND, REPAY, WRITE_OFF)


def _fk(table: str, *, ondelete: str, nullable: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class Lending(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "lending"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    project_id: Mapped[uuid.UUID] = _fk("project", ondelete="CASCADE")
    account_id: Mapped[uuid.UUID] = _fk("account", ondelete="RESTRICT")
    person: Mapped[str] = mapped_column(String(200), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    lent_on: Mapped[date] = mapped_column(Date, nullable=False)
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # agreed interest, percent a year (simple); a reminder of the terms, not charged automatically
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("app_user", ondelete="SET NULL", nullable=True)
    # "off" or "manual"; contacts, stops and automatic reminders live on the account's Debtor setup
    reminder_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="manual", server_default="manual")


class LendingEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "lending_entry"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    lending_id: Mapped[uuid.UUID] = _fk("lending", ondelete="CASCADE")
    on: Mapped[date] = mapped_column("entry_date", Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    principal: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False, default=0)
    interest: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    transaction_id: Mapped[uuid.UUID | None] = _fk("transaction", ondelete="SET NULL", nullable=True)


class LendingDocument(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A file kept with a loan as proof: a signed note, a transfer receipt, a photo."""

    __tablename__ = "lending_document"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    lending_id: Mapped[uuid.UUID] = _fk("lending", ondelete="CASCADE")
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[uuid.UUID | None] = _fk("app_user", ondelete="SET NULL", nullable=True)


class LendingReminder(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One reminder sent (or tried) for a loan: the history, and the guard against sending twice."""

    __tablename__ = "lending_reminder"
    __table_args__ = (
        Index(
            "uq_lending_reminder_auto_stage",
            "lending_id", "channel", "stage", text("coalesce(overdue_number, 0)"), "for_due_on",
            unique=True,
            postgresql_where=text("how = 'auto'"),
        ),
    )

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    lending_id: Mapped[uuid.UUID] = _fk("lending", ondelete="CASCADE")
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    how: Mapped[str] = mapped_column(String(10), nullable=False)
    stage: Mapped[str] = mapped_column(String(10), nullable=False)
    overdue_number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    for_due_on: Mapped[date] = mapped_column(Date, nullable=False)
