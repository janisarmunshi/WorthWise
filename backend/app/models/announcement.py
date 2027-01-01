"""General messages from CountPanda (sent from the authYantra console) and who has read them.

Neither table is household-scoped, so neither has row-level security: an announcement goes to every
user, and a read record belongs to one person across all their organisations. Only the inbox routes
touch ``announcement_read``, always filtered on the signed-in person's own id.

A withdrawal that arrives before its publish is stored as a placeholder with no content, so a late
publish can never bring the message back."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

KINDS = ("service", "promo")


class Announcement(Base):
    __tablename__ = "announcement"
    __table_args__ = (
        CheckConstraint(
            "withdrawn_at IS NOT NULL OR (kind IN ('service', 'promo') AND title IS NOT NULL AND body IS NOT NULL)",
            name="content_present",
        ),
        CheckConstraint("kind IS NULL OR kind IN ('service', 'promo')", name="kind_known"),
    )

    # authYantra's id for the message (no default: it always comes from the sender)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str | None] = mapped_column(String(10), nullable=True)
    title: Mapped[str | None] = mapped_column(String(80), nullable=True)
    body: Mapped[str | None] = mapped_column(String(500), nullable=True)
    link_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    link_label: Mapped[str | None] = mapped_column(String(30), nullable=True)
    show_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    show_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AnnouncementRead(Base):
    __tablename__ = "announcement_read"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True)
    announcement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("announcement.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
