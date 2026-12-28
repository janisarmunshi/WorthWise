"""Request and response shapes for the reminder levels and wording."""
from __future__ import annotations

from pydantic import BaseModel, Field, model_validator


class LevelIn(BaseModel):
    start_days: int = Field(ge=0, le=365)
    every_days: int | None = Field(default=None, ge=1, le=90)
    max_count: int | None = Field(default=None, ge=1, le=20)
    subject: str | None = Field(default=None, max_length=150)
    body: str | None = Field(default=None, max_length=4000)


class SettingsIn(BaseModel):
    heads_up: bool
    levels: list[LevelIn] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def _climb(self) -> "SettingsIn":
        for i in (1, 2, 3):
            if self.levels[i].every_days is None:
                raise ValueError(f"level {i} needs a repeat interval")
        for i in (2, 3):
            if self.levels[i].start_days <= self.levels[i - 1].start_days:
                raise ValueError("each level must start later than the one before it")
        return self


class LevelOut(BaseModel):
    number: int
    start_days: int
    every_days: int | None
    max_count: int | None
    subject: str
    body: str
    is_default_wording: bool


class SettingsOut(BaseModel):
    heads_up: bool
    saved: bool
    levels: list[LevelOut]


class PreviewIn(BaseModel):
    level: int = Field(ge=0, le=3)
    subject: str | None = Field(default=None, max_length=150)
    body: str | None = Field(default=None, max_length=4000)


class PreviewOut(BaseModel):
    subject: str
    body: str
    your_name: str
