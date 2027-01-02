"""Zakat Manager request and response bodies."""

from __future__ import annotations

from datetime import date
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


class HijriYear(BaseModel):
    year: int
    month_lengths: list[int]
    month_names: list[str]
