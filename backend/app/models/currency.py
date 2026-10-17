"""Currency catalog and dated exchange rates."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Currency(Base, TimestampMixin):
    """ISO 4217 currency. Primary key is the 3-letter code itself."""

    __tablename__ = "currency"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    symbol: Mapped[str | None] = mapped_column(String(8), nullable=True)
    decimals: Mapped[int] = mapped_column(Integer, default=2, nullable=False)


class ExchangeRate(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One ``base -> quote`` rate as of a date. ``household_id`` NULL = system/global feed."""

    __tablename__ = "exchange_rate"
    __table_args__ = (
        UniqueConstraint(
            "household_id",
            "base_currency",
            "quote_currency",
            "as_of_date",
            name="exchange_rate_unique_per_day",
        ),
    )

    household_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    quote_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(20, 10), nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(50), default="manual", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="SET NULL"),
        nullable=True,
    )
