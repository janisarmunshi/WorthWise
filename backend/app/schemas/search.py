"""Global search results: one group per kind of record, always all kinds, in a fixed order."""

from __future__ import annotations

import uuid
import datetime as dt
from decimal import Decimal

from pydantic import BaseModel

KINDS = ("transactions", "loans", "lendings", "recurring", "holdings", "accounts", "payees", "todos")


class SearchHit(BaseModel):
    kind: str
    id: uuid.UUID
    title: str
    subtitle: str = ""
    project_name: str | None = None
    date: dt.date | None = None
    amount: Decimal | None = None
    currency: str | None = None
    status: str | None = None
    folder_id: uuid.UUID | None = None  # a to-do opens by picking its folder


class SearchGroup(BaseModel):
    kind: str
    hits: list[SearchHit]
    more: bool = False


class SearchResponse(BaseModel):
    groups: list[SearchGroup]
    # how the query was read, so "See all in Transactions" shows the same entries
    words: list[str] = []
    amount_min: Decimal | None = None
    amount_max: Decimal | None = None
