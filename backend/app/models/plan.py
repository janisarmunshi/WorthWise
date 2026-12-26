"""Saved monthly plans.

* ``PlanMonth``    — a project's month whose projections have been saved (once, when it starts).
* ``PlanLine``     — one income or expense category in a saved month: ``original_amount`` is what the
  month was saved with and never changes; ``amount`` is the current figure a person may edit.
* ``PlanOverride`` — a person's figure for a category: from ``from_period`` on, or only that month.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


def _household() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True)


def _project() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True)


def _account() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("account.id", ondelete="CASCADE"), nullable=False)


class PlanMonth(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "plan_month"
    __table_args__ = (UniqueConstraint("project_id", "period", name="uq_plan_month_project_period"),)

    household_id: Mapped[uuid.UUID] = _household()
    project_id: Mapped[uuid.UUID] = _project()
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlanLine(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "plan_line"
    __table_args__ = (UniqueConstraint("project_id", "period", "account_id", name="uq_plan_line_month_account"),)

    household_id: Mapped[uuid.UUID] = _household()
    project_id: Mapped[uuid.UUID] = _project()
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    account_id: Mapped[uuid.UUID] = _account()
    original_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class PlanOverride(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "plan_override"
    __table_args__ = (
        UniqueConstraint("project_id", "account_id", "from_period", "only_month", name="uq_plan_override"),
    )

    household_id: Mapped[uuid.UUID] = _household()
    project_id: Mapped[uuid.UUID] = _project()
    account_id: Mapped[uuid.UUID] = _account()
    from_period: Mapped[str] = mapped_column(String(7), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    only_month: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
