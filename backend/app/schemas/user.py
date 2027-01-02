"""User + preferences DTOs."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMModel


class UserRead(ORMModel):
    id: uuid.UUID
    email: str | None
    phone: str | None
    display_name: str | None
    avatar_url: str | None
    default_household_id: uuid.UUID | None
    default_project_id: uuid.UUID | None
    default_currency: str | None
    locale: str | None
    time_zone: str | None
    enter_as_tab: bool
    zakat_enabled: bool = False


class OptionalFeatures(BaseModel):
    """Features each person switches on for themselves (Profile > Optional features)."""

    zakat_manager: bool


class PreferencesUpdate(BaseModel):
    default_project_id: uuid.UUID | None = None
    default_currency: str | None = Field(default=None, min_length=3, max_length=3)
    locale: str | None = None
    time_zone: str | None = Field(default=None, max_length=64)
    enter_as_tab: bool | None = None

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        """A real IANA zone name (alerts go at 9 am there); folder names such as "America" are refused."""
        if v is None:
            return v
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        if not v or v.startswith(("/", ".")) or ".." in v:
            raise ValueError("unknown time zone")
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValueError("unknown time zone") from exc
        return v


class NotificationSettings(BaseModel):
    """A person's own notification settings (the same in every organisation)."""

    whatsapp_number: str | None
    whatsapp_opt_in: bool
    todo_alert_email: bool
    todo_alert_whatsapp: bool
    subscription_alert_email: bool
    subscription_alert_whatsapp: bool
    whatsapp_available: bool
    todo_alert_inapp: bool
    subscription_alert_inapp: bool
    promo_messages: bool  # offers from CountPanda in the bell (service notices always show)


class NotificationSettingsIn(BaseModel):
    whatsapp_number: str | None = Field(default=None, max_length=40)
    whatsapp_opt_in: bool | None = None
    todo_alert_email: bool | None = None
    todo_alert_whatsapp: bool | None = None
    subscription_alert_email: bool | None = None
    subscription_alert_whatsapp: bool | None = None
    todo_alert_inapp: bool | None = None
    subscription_alert_inapp: bool | None = None
    promo_messages: bool | None = None

    @field_validator("whatsapp_number")
    @classmethod
    def _number(cls, v: str | None) -> str | None:
        from app.schemas.lending import normalize_phone

        return normalize_phone(v)
