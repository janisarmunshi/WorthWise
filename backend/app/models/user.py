"""Local mirror of an authYantra identity (JIT-provisioned on first login)."""

from __future__ import annotations

import uuid

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AppUser(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """A CountPanda user. Authentication lives entirely in authYantra; we key on ``auth_subject``."""

    __tablename__ = "app_user"

    # authYantra ``sub`` claim — the stable identity key.
    auth_subject: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)

    email: Mapped[str | None] = mapped_column(String(320), index=True, nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    # User preferences / defaults.
    default_household_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("household.id", ondelete="SET NULL"),
        nullable=True,
    )
    default_project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project.id", ondelete="SET NULL"),
        nullable=True,
    )
    default_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    locale: Mapped[str | None] = mapped_column(String(20), nullable=True)
    time_zone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # UX preference: Enter key behaves like Tab in data-entry forms.
    enter_as_tab: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # where they came from when they signed up (the ?src= of the link), first-party only
    signup_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # last time they used CountPanda (stamped at most hourly); nominee inactivity is measured from it
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # their personal invite code (?ref=), made on first use, and who referred them
    referral_code: Mapped[str | None] = mapped_column(String(16), unique=True, nullable=True)
    referred_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # WhatsApp notifications: the number (E.164) and when they agreed; both needed before any WhatsApp
    whatsapp_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    whatsapp_opt_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # to-do alerts the day before a to-do is due, per channel (their own setting across organisations)
    todo_alert_email: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    todo_alert_whatsapp: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    subscription_alert_email: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    subscription_alert_whatsapp: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    # the same alerts in the bell (in-app), per alert type
    todo_alert_inapp: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    subscription_alert_inapp: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    # when they switched off promotional messages in the bell; empty means offers show
    promo_off_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Zakat Manager: off until the person switches it on; when they first did
    zakat_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    zakat_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
