"""Holding DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal[
    "stock", "mutual_fund", "bond", "crypto", "fixed_deposit", "retirement", "gold", "property", "vehicle", "other"
]
TradeKind = Literal["buy", "sell", "dividend", "bonus"]


class HoldingIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Kind
    project_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    symbol: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)


class TradeIn(BaseModel):
    kind: TradeKind
    on: date
    # units bought, sold or added (blank for a dividend)
    units: Decimal = Field(default=Decimal(0), ge=0, max_digits=24, decimal_places=8)
    # what a purchase cost, what a sale brought in, or the dividend or interest received
    amount: Decimal = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=4)
    # the account the money leaves or arrives in
    pay_account_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=300)


class PriceIn(BaseModel):
    as_of: date
    price: Decimal = Field(gt=0, max_digits=24, decimal_places=8)


class TradeRead(BaseModel):
    id: uuid.UUID
    on: date
    kind: str
    units: Decimal
    amount: Decimal
    note: str | None
    transaction_id: uuid.UUID | None
    gain: Decimal | None = None


class PriceRead(BaseModel):
    id: uuid.UUID
    as_of: date
    price: Decimal


class HoldingRead(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    project_id: uuid.UUID
    account_id: uuid.UUID
    currency: str
    symbol: str | None
    notes: str | None
    units: Decimal
    cost: Decimal
    price: Decimal | None
    price_date: date | None
    market_value: Decimal | None
    unrealised: Decimal | None
    realised: Decimal
    income: Decimal
    xirr: float | None


class HoldingDetail(HoldingRead):
    trades: list[TradeRead]
    prices: list[PriceRead]


class KindShare(BaseModel):
    kind: str
    value: Decimal
    percent: float


class Portfolio(BaseModel):
    currency: str
    as_of: date
    value: Decimal
    cost: Decimal
    unrealised: Decimal
    realised: Decimal
    income: Decimal
    xirr: float | None
    allocation: list[KindShare]
    # holdings left out of the totals for want of an exchange rate or a price
    unpriced: list[str]
    missing_rates: list[str]


class GainRow(BaseModel):
    holding: str
    kind: str
    sold: date
    units: Decimal
    proceeds: Decimal
    cost: Decimal
    gain: Decimal
    days_held: int
    term: Literal["short", "long"]
    currency: str


class GainsReport(BaseModel):
    date_from: date | None
    date_to: date
    long_term_days: int
    rows: list[GainRow]
    short_total: Decimal
    long_total: Decimal
