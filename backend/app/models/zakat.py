"""Zakat Manager: each person's own settings, private asset cards and audit trail (per organisation).

Every row belongs to one person (``user_id``) in one organisation (``household_id``). The household RLS
policy keeps organisations apart; keeping people apart is the app's job (``services/zakat/access.py``),
because an open nominee's RLS user is the household owner. Nothing here is in the family backup.

A ``ZakatCard`` is one person's view of one asset: whether it is theirs and what share, how it is used, and for
gold or silver the weight, purity and jewellery allowance. It points at exactly one holding, account or Money
lent record; two family members keep separate cards on the same gold.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

RULE_SETS = ("hanafi", "maliki", "shafii", "hanbali", "custom")
CALENDARS = ("umm_al_qura", "tabular")
REMIND_DAYS = (30, 14, 7, 0)
USAGES = ("personal", "investment", "business", "resale", "other")
DETAILS = ("residence", "rental", "resale", "investment", "under_construction", "agricultural", "land_personal", "other")
FORMS = ("jewellery", "investment", "utensil")
METALS = ("gold", "silver")


def _in(column: str, values: tuple[str, ...], nullable: bool = True) -> str:
    listed = ", ".join(f"'{v}'" for v in values)
    return f"{column} IS NULL OR {column} IN ({listed})" if nullable else f"{column} IN ({listed})"


def _household() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("household.id", ondelete="CASCADE"), nullable=False)


def _person() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False)


class ZakatSettings(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "zakat_settings"
    __table_args__ = (
        UniqueConstraint("household_id", "user_id", name="uq_zakat_settings_household_id_user_id"),
        CheckConstraint(_in("rule_set", RULE_SETS), name="rule_set_known"),
        CheckConstraint(_in("calendar", CALENDARS, nullable=False), name="calendar_known"),
        CheckConstraint("day_offset BETWEEN -2 AND 2", name="day_offset_range"),
        CheckConstraint(
            "(anniversary_month IS NULL AND anniversary_day IS NULL) OR "
            "(anniversary_month BETWEEN 1 AND 12 AND anniversary_day BETWEEN 1 AND 30)",
            name="anniversary_valid",
        ),
        CheckConstraint(_in("nisab_basis", METALS), name="nisab_basis_known"),
        CheckConstraint(_in("debt_rule", ("all", "next_12_months", "due_now")), name="debt_rule_known"),
        CheckConstraint("remind_days <@ ARRAY[30, 14, 7, 0]::smallint[]", name="remind_days_known"),
    )

    household_id: Mapped[uuid.UUID] = _household()
    user_id: Mapped[uuid.UUID] = _person()
    # None: not chosen yet (the person picks one before their first calculation)
    rule_set: Mapped[str | None] = mapped_column(String(10), nullable=True)
    calendar: Mapped[str] = mapped_column(String(12), nullable=False, default="umm_al_qura", server_default="umm_al_qura")
    # the person's local month starts this many days after the chosen calendar's (moon sighting)
    day_offset: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, server_default="0")
    # the intended Hijri anniversary, kept exactly as chosen (day 30 stays 30 in 29-day years)
    anniversary_month: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    anniversary_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    # None: the rule set's default (used from release 2)
    nisab_basis: Mapped[str | None] = mapped_column(String(6), nullable=True)
    debt_rule: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # reminders (used from release 4)
    remind_days: Mapped[list[int]] = mapped_column(
        ARRAY(SmallInteger), nullable=False, default=lambda: [7, 0], server_default=text("'{7,0}'")
    )
    remind_email: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    remind_inapp: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    ramadan_reminder: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class ZakatCard(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "zakat_card"
    __table_args__ = (
        CheckConstraint("num_nonnulls(holding_id, account_id, lending_id) = 1", name="one_target"),
        CheckConstraint("share_pct BETWEEN 0 AND 100", name="share_range"),
        CheckConstraint("weight_allowance_pct BETWEEN 0 AND 100", name="allowance_range"),
        CheckConstraint("weight_g IS NULL OR weight_g >= 0", name="weight_positive"),
        CheckConstraint("purity_fraction IS NULL OR (purity_fraction > 0 AND purity_fraction <= 1)", name="purity_range"),
        CheckConstraint(_in("metal", METALS), name="metal_known"),
        CheckConstraint(_in("usage", USAGES), name="usage_known"),
        CheckConstraint(_in("form", FORMS), name="form_known"),
        CheckConstraint(_in("treatment_override", ("include", "exclude")), name="override_known"),
        Index("ix_zakat_card_household_id", "household_id"),
        Index("uq_zakat_card_user_holding", "user_id", "holding_id", unique=True,
              postgresql_where=text("holding_id IS NOT NULL")),
        Index("uq_zakat_card_user_account", "user_id", "account_id", unique=True,
              postgresql_where=text("account_id IS NOT NULL")),
        Index("uq_zakat_card_user_lending", "user_id", "lending_id", unique=True,
              postgresql_where=text("lending_id IS NOT NULL")),
    )

    household_id: Mapped[uuid.UUID] = _household()
    user_id: Mapped[uuid.UUID] = _person()
    holding_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("holding.id", ondelete="CASCADE"), nullable=True
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("account.id", ondelete="CASCADE"), nullable=True
    )
    lending_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("lending.id", ondelete="CASCADE"), nullable=True
    )
    metal: Mapped[str | None] = mapped_column(String(6), nullable=True)
    usage: Mapped[str | None] = mapped_column(String(12), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(20), nullable=True)
    form: Mapped[str | None] = mapped_column(String(12), nullable=True)
    share_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal(100), server_default="100")
    weight_g: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    purity: Mapped[str | None] = mapped_column(String(8), nullable=True)
    purity_fraction: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    weight_allowance_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal(0), server_default="0"
    )
    treatment_override: Mapped[str | None] = mapped_column(String(8), nullable=True)
    # the person answered "Is this yours?" with no
    not_mine: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ZakatAudit(Base, UUIDPrimaryKeyMixin):
    """Append-only: rows are never changed; ``before``/``after`` hold the person's own Zakat values."""

    __tablename__ = "zakat_audit"
    __table_args__ = (Index("ix_zakat_audit_household_user_at", "household_id", "user_id", "at"),)

    household_id: Mapped[uuid.UUID] = _household()
    user_id: Mapped[uuid.UUID] = _person()
    entity: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(12), nullable=False)
    before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
