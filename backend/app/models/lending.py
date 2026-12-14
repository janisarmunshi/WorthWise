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

from sqlalchemy import Date, ForeignKey, Numeric, String, Text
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
