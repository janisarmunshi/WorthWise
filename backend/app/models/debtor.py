"""Reminders to people who owe you: one setup per receivable account, and the organisation's levels.

A ``Debtor`` is the reminder setup of one receivable account (a loan's account, a tenant's rent
account, a customer's account): who owes it, how to reach them, whether reminders are switched on,
and the owner's hold, raise and pause. ``DebtReminderSettings`` holds the organisation's timing and
wording for the four levels; ``None`` in ``levels`` (or a missing row) means the defaults.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Debtor(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "debtor"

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
        unique=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # how to reach them (phone as E.164)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    whatsapp_consent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # every address they stopped reminders from: {email: ISO time of the stop}
    stops: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    # bumping this invalidates every stop link issued for the account
    link_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    term_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # the date the opening balance counts as charged (None: the account's created date)
    owed_since: Mapped[date | None] = mapped_column(Date, nullable=True)
    # the level frozen when hold was switched on (None: no hold), and the owner's raised level
    hold_level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    raised_level: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    paused_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Final's limit reached for the oldest unpaid charge due on this date; noted once in the
    # morning email
    ended_for: Mapped[date | None] = mapped_column(Date, nullable=True)
    ended_noted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    set_up_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )


class DebtReminderSettings(Base):
    __tablename__ = "debt_reminder_settings"

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), primary_key=True
    )
    # four dicts {start_days, every_days, max_count, subject, body}; level 0 start_days = days
    # before due, the others = days late; None (here or in a field) means the default
    levels: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    heads_up: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
