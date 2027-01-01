"""The bell's inbox: what the list shows, the unread count and marking items read."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class InboxItem(BaseModel):
    id: uuid.UUID
    source: Literal["alert", "announcement"]
    kind: str
    title: str
    body: str
    link_url: str | None
    link_label: str | None
    at: datetime
    read: bool
    pinned: bool


class InboxPage(BaseModel):
    items: list[InboxItem]
    next: str | None


class InboxCount(BaseModel):
    unread: int


class InboxRef(BaseModel):
    source: Literal["alert", "announcement"]
    id: uuid.UUID


class InboxRead(BaseModel):
    items: list[InboxRef] = Field(default_factory=list, max_length=200)
    all: bool = False

    @model_validator(mode="after")
    def _one_of(self) -> InboxRead:
        if not self.all and not self.items:
            raise ValueError("give items or all")
        return self
