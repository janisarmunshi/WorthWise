"""Currency + exchange-rate DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class CurrencyRead(ORMModel):
    code: str
    name: str
    symbol: str | None
    decimals: int


class ExchangeRateCreate(BaseModel):
    base_currency: str = Field(min_length=3, max_length=3)
    quote_currency: str = Field(min_length=3, max_length=3)
    rate: Decimal = Field(gt=0)
    as_of_date: date
    source: str = "manual"


class ExchangeRateRead(ORMModel):
    id: uuid.UUID
    base_currency: str
    quote_currency: str
    rate: Decimal
    as_of_date: date
    source: str


class ConvertResult(BaseModel):
    from_currency: str
    to_currency: str
    on_date: date
    amount: Decimal
    rate: Decimal
    converted: Decimal
    rate_as_of: date  # the date of the rate actually used (nearest on-or-before)
