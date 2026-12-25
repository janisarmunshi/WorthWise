"""Project access chosen for a person before their first CountPanda visit, keyed by email.

Set when an admin invites someone from CountPanda, or sets access for a roster member who has not
opened CountPanda yet. Applied (and removed) when that person's membership row is first created.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MemberInviteAccess(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "member_invite_access"
    __table_args__ = (UniqueConstraint("household_id", "email"),)

    household_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False, index=True)
    # stored lower-case
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    can_view_shadow: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # [{"project_id": "...", "access_level": "viewer|editor|manager"}]
    project_access: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
