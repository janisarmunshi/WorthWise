"""Recurring entries: a transaction that repeats on a schedule (salary, rent, an RD instalment).

The schedule is kept as a start date, a frequency and an interval; ``next_index`` counts how many
occurrences are already handled (created or skipped) and ``next_due`` is the date of the next one,
``None`` once the schedule has run out. Entries made from it carry ``recurring_entry_id`` and the
due date they stand for, which is unique, so an occurrence can never be created twice.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class RecurringEntry(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "recurring_entry"

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    payee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payee.id", ondelete="SET NULL"), nullable=True
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    # [{account_id, direction, amount|null, memo|null}]; amounts may be empty for review drafts.
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    # what the entry is for, so the app can show subscriptions and bills apart from the rest
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="general", server_default="general")
    # "post": posted on its date; "draft": left as a draft to check and post.
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="post")

    frequency: Mapped[str] = mapped_column(String(10), nullable=False)
    interval: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    max_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_due: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    last_due: Mapped[date | None] = mapped_column(Date, nullable=True)
    generated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    # a subscription's "Assigned to": told the day before each charge, with its creator
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
