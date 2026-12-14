"""How far ahead a person wants email reminders of bills and instalments, per organization."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Date, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

REMINDER_CHOICES = (0, 1, 3, 7)  # days ahead; 0 = off
# with no saved choice: owners and admins hear 3 days ahead, everyone else nothing
DEFAULT_FOR_MANAGERS = 3


class ReminderPref(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "reminder_pref"
    __table_args__ = (UniqueConstraint("household_id", "user_id"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False, index=True)
    days_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # the person's local date of the last digest check, so they get at most one a day
    last_sent_on: Mapped[date | None] = mapped_column(Date, nullable=True)
