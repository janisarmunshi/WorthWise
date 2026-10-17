"""Envelope budgeting: a monthly allocation against an expense/income account (= "category").

Additive alongside the existing flat ``Budget`` model (a spending cap per project/period) — this
is a different, per-category concept modeled on Actual Budget's envelope system. See
``app.services.envelope`` for how ``allocated`` here combines with actual transaction activity to
produce ``available``/``to_budget`` figures (computed, not stored).
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import Boolean, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import CarryoverMode


class CategoryBudget(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "category_budget"
    __table_args__ = (UniqueConstraint("household_id", "account_id", "period"),)

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("account.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # "YYYY-MM" — matches the existing Budget.period convention.
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    allocated: Mapped[Decimal] = mapped_column(Numeric(20, 4), default=0, nullable=False)
    carryover_mode: Mapped[CarryoverMode] = mapped_column(
        Enum(CarryoverMode, name="carryover_mode"),
        default=CarryoverMode.rollover,
        nullable=False,
    )
    # Income categories only: hold this period's activity out of "to budget" until next month.
    hold_for_next_month: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
