"""Statement layouts: where a card statement prints its totals (label words only, never amounts).

An organisation's own layouts carry its ``household_id``; a layout the platform admin shared with
everyone is a separate copy with no household. Status: private, offered (to the admin), shared,
declined (with the admin's note), withdrawn (a shared layout taken back).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

STATUSES = ("private", "offered", "shared", "declined", "withdrawn")


class StatementLayout(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "statement_layout"
    __table_args__ = (
        CheckConstraint(
            "status IN ('private', 'offered', 'shared', 'declined', 'withdrawn')", name="status_known"
        ),
    )

    household_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    bank: Mapped[str] = mapped_column(String(80), nullable=False, server_default="")
    # {figure: {"label": str, "where": "same_line" | "below", "index": int}}
    anchors: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="private")
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("statement_layout.id", ondelete="SET NULL"), nullable=True
    )
    admin_note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    offered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
