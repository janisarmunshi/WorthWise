"""Bank reconciliation: a statement's closing balance checked against the entries marked cleared.

One row is one pass over one account for one statement. While ``completed_at`` is empty the pass
is open and its marks can change; once completed, the lines it holds are reconciled and their
entries can no longer be voided or corrected (reverse them instead). ``Transaction lines`` point at
the pass through ``reconciliation_id``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Reconciliation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "reconciliation"

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    statement_date: Mapped[date] = mapped_column(Date, nullable=False)
    # the closing balance the statement shows, on the account's own side (what you hold, or what you owe)
    statement_balance: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
