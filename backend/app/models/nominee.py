"""A person an owner names to reach the books read-only if something happens to them."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

# invited: link emailed, not accepted yet | ready: accepted, no access | requested: waiting period
# running (asked by the nominee, or started by owner inactivity) | open: read-only access
NOMINEE_STATUSES = ("invited", "ready", "requested", "open")
WAIT_DAYS = (1, 7, 14, 30)
INACTIVITY_DAYS = (30, 60, 90, 180)


class Nominee(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "nominee"
    __table_args__ = (UniqueConstraint("household_id", "email"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    nominee_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="invited")
    wait_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    inactivity_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # sha256 of the one-time accept token; cleared once accepted
    token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    # "request" when the nominee asked, "inactivity" when the owner's absence started the wait
    requested_by: Mapped[str | None] = mapped_column(String(20), nullable=True)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
