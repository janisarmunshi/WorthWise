"""A person an owner names to reach the books read-only if something happens to them."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, true
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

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
    # when the nominee was emailed about the nomination; null: the owner chose not to tell them yet, so
    # they are told only once the owner has been away for ``inactivity_days``
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # true: every project; false: only the projects listed in ``projects``
    all_projects: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=true())
    projects: Mapped[list[NomineeProject]] = relationship(lazy="selectin", cascade="all, delete-orphan")


class NomineeProject(Base, UUIDPrimaryKeyMixin):
    """A project a nominee may see when they do not have all projects."""

    __tablename__ = "nominee_project"
    __table_args__ = (UniqueConstraint("nominee_id", "project_id"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False)
    nominee_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("nominee.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"), nullable=False, index=True)
