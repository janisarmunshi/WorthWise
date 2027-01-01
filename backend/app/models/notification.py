"""One automated message to send, or sent: the notification queue.

No message text is kept. The sender renders the message from its subject (a to-do, a loan) when it
sends, and records only what it was about, when, the address used and the outcome."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

STATUSES = ("queued", "sending", "sent", "failed", "cancelled")
CHANNELS = ("email", "whatsapp", "inapp")


class Notification(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "notification"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed', 'cancelled')", name="status_known"),
        CheckConstraint("channel IN ('email', 'whatsapp', 'inapp')", name="channel_known"),
        Index("ix_notification_due", "send_at", postgresql_where=text("status = 'queued'")),
        Index("ix_notification_subject", "kind", "subject_id"),
        Index("ix_notification_created_at", "created_at"),
    )

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    # the to-do or loan it is about (no foreign key: the table depends on the kind)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(10), nullable=False)
    # the member it goes to; for a message to a borrower, the member it is sent for
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True)
    # filled when it is sent: the address or number actually used
    to_address: Mapped[str | None] = mapped_column(String(320), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    # the date it is about (a to-do's target date, a loan's due date) and the step of its schedule
    for_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    stage: Mapped[str | None] = mapped_column(String(10), nullable=True)
    stage_number: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    send_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default="0")
    # a short label of what went wrong, never message text
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # in-app rows only: when the person read it in the bell
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
