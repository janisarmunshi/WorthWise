"""Zakat Manager request and response bodies."""

from __future__ import annotations

from pydantic import BaseModel


class ZakatStatus(BaseModel):
    enabled: bool
