"""Budget model: a monthly spending limit for a project or the whole organization."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Date, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Budget(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Household-scoped budget record. A budget may be project-scoped or household-wide."""

    __tablename__ = "budget"

    household_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(50), default="project", nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    limit_amount: Mapped[float] = mapped_column(Numeric(20, 4), default=0, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # copied into the next month when that month's plan is saved
    carry_forward: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")

    project: Mapped[object | None] = relationship("Project")
