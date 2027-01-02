"""Zakat Manager request and response bodies."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

RuleSet = Literal["hanafi", "maliki", "shafii", "hanbali", "custom"]
CalendarName = Literal["umm_al_qura", "tabular"]


class ZakatStatus(BaseModel):
    enabled: bool


class Anniversary(BaseModel):
    """The next time the intended Hijri anniversary falls, in the person's local calendar."""

    hijri: str
    gregorian: date
    shortened: bool  # day 30 chosen, this year's month has 29 days: the 29th is used
    approximate: bool  # outside the Umm al-Qura tables: worked out with the tabular calendar


class ZakatSettingsRead(BaseModel):
    rule_set: RuleSet | None
    calendar: CalendarName
    day_offset: int
    anniversary_month: int | None
    anniversary_day: int | None
    currency: str | None
    anniversary: Anniversary | None
    today_hijri: str


class ZakatSettingsIn(BaseModel):
    """Only the fields sent are changed. The anniversary month and day are sent together."""

    rule_set: RuleSet | None = None
    calendar: CalendarName | None = None
    day_offset: int | None = Field(default=None, ge=-2, le=2)
    anniversary_month: int | None = Field(default=None, ge=1, le=12)
    anniversary_day: int | None = Field(default=None, ge=1, le=30)
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @model_validator(mode="after")
    def _together(self) -> ZakatSettingsIn:
        sent = self.model_fields_set
        if ("anniversary_month" in sent) != ("anniversary_day" in sent):
            raise ValueError("send the anniversary month and day together")
        if (self.anniversary_month is None) != (self.anniversary_day is None):
            raise ValueError("set both the anniversary month and day, or clear both")
        if "calendar" in sent and self.calendar is None:
            raise ValueError("choose a calendar")
        if "day_offset" in sent and self.day_offset is None:
            raise ValueError("send a day offset from -2 to 2")
        return self


class DeleteAllIn(BaseModel):
    confirm: Literal["DELETE"]


class HijriYear(BaseModel):
    year: int
    month_lengths: list[int]
    month_names: list[str]


# ---- private asset cards -------------------------------------------------------------------------------

Metal = Literal["gold", "silver"]
Usage = Literal["personal", "investment", "business", "resale", "other"]
Detail = Literal["residence", "rental", "resale", "investment", "under_construction", "agricultural", "land_personal", "other"]
Form = Literal["jewellery", "investment", "utensil"]
Purity = Literal["24K", "22K", "21K", "18K", "other"]


class ZakatCardIn(BaseModel):
    """The whole card, saved as one (fields left out go back to their defaults). Exactly one target."""

    holding_id: uuid.UUID | None = None
    account_id: uuid.UUID | None = None
    lending_id: uuid.UUID | None = None
    metal: Metal | None = None
    usage: Usage | None = None
    detail: Detail | None = None
    form: Form | None = None
    share_pct: Decimal = Field(default=Decimal(100), ge=0, le=100, max_digits=5, decimal_places=2)
    weight_g: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=4)
    purity: Purity | None = None
    purity_fraction: Decimal | None = Field(default=None, gt=0, le=1, max_digits=5, decimal_places=4)
    weight_allowance_pct: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=5, decimal_places=2)
    treatment_override: Literal["include", "exclude"] | None = None
    not_mine: bool = False
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _one_target(self) -> ZakatCardIn:
        if sum(x is not None for x in (self.holding_id, self.account_id, self.lending_id)) != 1:
            raise ValueError("choose exactly one holding, account or Money lent record")
        return self


class CardTarget(BaseModel):
    type: Literal["holding", "account", "lending"]
    id: uuid.UUID
    name: str


class ZakatCardRead(BaseModel):
    id: uuid.UUID
    target: CardTarget
    metal: str | None
    usage: str | None
    detail: str | None
    form: str | None
    share_pct: Decimal
    weight_g: Decimal | None
    purity: str | None
    purity_fraction: Decimal | None
    weight_allowance_pct: Decimal
    treatment_override: str | None
    not_mine: bool
    confirmed_at: datetime | None
    note: str | None
    updated_at: datetime
