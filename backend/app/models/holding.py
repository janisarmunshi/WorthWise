"""Investments and assets: a holding with its trades and prices.

Each holding has its own ledger account (under Investments or Fixed Assets) that carries what the
units cost; buying and selling post entries against it. Units, gains and returns are worked out
from the trades by ``app.services.portfolio``, and a holding's value comes from the latest price
you entered, so a property or a gold coin works the same way as a share.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


DEPOSIT_KINDS = ("fixed_deposit", "recurring_deposit")


def _fk(table: str, *, ondelete: str, nullable: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


class Holding(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "holding"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    project_id: Mapped[uuid.UUID] = _fk("project", ondelete="CASCADE")
    account_id: Mapped[uuid.UUID] = _fk("account", ondelete="RESTRICT")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    symbol: Mapped[str | None] = mapped_column(String(40), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = _fk("app_user", ondelete="SET NULL", nullable=True)
    # percent a year the thing loses (reducing balance); its value is estimated from the last valuation
    depreciation_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 3), nullable=True)
    # who should receive this asset: a note for the people you leave, not a legal instruction
    nominee_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # where daily prices come from automatically ("amfi", "coingecko"), using ``symbol`` as the code
    price_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # deposits: what the bank pays and when. All empty for other holdings (and for a deposit kept the old way).
    deposit_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    maturity_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # the schedule covers events after this date
    schedule_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 3), nullable=True)
    compounding: Mapped[str | None] = mapped_column(String(12), nullable=True)
    interest_mode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    instalment: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    pay_account_id: Mapped[uuid.UUID | None] = _fk("account", ondelete="SET NULL", nullable=True)
    renewed_from_id: Mapped[uuid.UUID | None] = _fk("holding", ondelete="SET NULL", nullable=True)
    closed_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    @property
    def is_deposit(self) -> bool:
        return self.kind in DEPOSIT_KINDS and self.rate is not None


class HoldingDocument(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A file kept with a holding: a deed, a certificate, an insurance policy."""

    __tablename__ = "holding_document"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    holding_id: Mapped[uuid.UUID] = _fk("holding", ondelete="CASCADE")
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[uuid.UUID | None] = _fk("app_user", ondelete="SET NULL", nullable=True)


class HoldingTrade(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "holding_trade"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    holding_id: Mapped[uuid.UUID] = _fk("holding", ondelete="CASCADE")
    on: Mapped[date] = mapped_column("trade_date", Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    units: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False, default=0)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    transaction_id: Mapped[uuid.UUID | None] = _fk("transaction", ondelete="SET NULL", nullable=True)


class HoldingPrice(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "holding_price"

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    holding_id: Mapped[uuid.UUID] = _fk("holding", ondelete="CASCADE")
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    # the price of one unit (for a property or a valuable, of the whole thing held as one unit)
    price: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    # "feed" when fetched automatically; empty when someone entered it
    source: Mapped[str | None] = mapped_column(String(20), nullable=True)


class DepositEvent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One dated thing a deposit's schedule expects: an instalment, a round of interest, or the maturity."""

    __tablename__ = "deposit_event"
    __table_args__ = (Index("ix_deposit_event_holding_id_due_date", "holding_id", "due_date"),)

    household_id: Mapped[uuid.UUID] = _fk("household", ondelete="CASCADE")
    holding_id: Mapped[uuid.UUID] = _fk("holding", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(String(12), nullable=False)  # instalment | interest | maturity
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="waiting", server_default="waiting")
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    tds: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    transaction_id: Mapped[uuid.UUID | None] = _fk("transaction", ondelete="SET NULL", nullable=True)
    trade_id: Mapped[uuid.UUID | None] = _fk("holding_trade", ondelete="SET NULL", nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
