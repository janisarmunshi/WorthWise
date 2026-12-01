"""Currency + exchange-rate DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, computed_field

from app.schemas.common import ORMModel


class CurrencyRead(ORMModel):
    code: str
    name: str
    symbol: str | None
    decimals: int


class ExchangeRateCreate(BaseModel):
    base_currency: str = Field(min_length=3, max_length=3)
    quote_currency: str = Field(min_length=3, max_length=3)
    rate: Decimal = Field(gt=0, max_digits=20, decimal_places=10)
    as_of_date: date
    source: str = "manual"


class ExchangeRateRead(ORMModel):
    id: uuid.UUID
    base_currency: str
    quote_currency: str
    rate: Decimal
    as_of_date: date
    source: str
    household_id: uuid.UUID | None = Field(default=None, exclude=True)

    @computed_field
    @property
    def is_global(self) -> bool:
        return self.household_id is None


class ConvertResult(BaseModel):
    from_currency: str
    to_currency: str
    on_date: date
    amount: Decimal
    rate: Decimal
    converted: Decimal
    rate_as_of: date  # the date of the rate actually used (nearest on-or-before)
