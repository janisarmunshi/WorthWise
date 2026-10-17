"""Shared schema primitives."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ORMModel(BaseModel):
    """Base for read DTOs sourced from ORM objects."""

    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    """Cursor-friendly list envelope. ``next_cursor`` is opaque (None = last page)."""

    items: list[T]
    next_cursor: str | None = None
