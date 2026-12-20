"""Holding DTOs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal[
    "stock", "mutual_fund", "bond", "crypto", "fixed_deposit", "recurring_deposit", "retirement", "gold", "property", "vehicle", "other"
]
TradeKind = Literal["buy", "sell", "dividend", "bonus"]
PriceSource = Literal["amfi", "coingecko"]


class HoldingIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Kind
    project_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    symbol: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=1000)
    depreciation_rate: Decimal | None = Field(default=None, gt=0, le=100, max_digits=6, decimal_places=3)
    nominee_name: str | None = Field(default=None, max_length=200)
    price_source: PriceSource | None = None


class HoldingUpdate(BaseModel):
    """Only the fields sent change; send null to clear one."""

    notes: str | None = Field(default=None, max_length=1000)
    symbol: str | None = Field(default=None, max_length=40)
    depreciation_rate: Decimal | None = Field(default=None, gt=0, le=100, max_digits=6, decimal_places=3)
    nominee_name: str | None = Field(default=None, max_length=200)
    price_source: PriceSource | None = None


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
    source: str | None = None


class DocumentRead(BaseModel):
    id: uuid.UUID
    name: str
    content_type: str
    size: int
    created_at: datetime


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
    # the price is worked out from the depreciation rate, not entered or fetched
    estimated: bool = False
    depreciation_rate: Decimal | None = None
    nominee_name: str | None = None
    price_source: str | None = None


class HoldingDetail(HoldingRead):
    trades: list[TradeRead]
    prices: list[PriceRead]
    documents: list[DocumentRead] = []


class HistoryPoint(BaseModel):
    on: date
    value: Decimal
    cost: Decimal
    # what the same money would be worth at the benchmark rate
    benchmark: Decimal
    # false when some holding had no price yet and was counted at cost
    all_priced: bool


class PortfolioHistory(BaseModel):
    currency: str
    benchmark_rate: Decimal
    points: list[HistoryPoint]
    missing_rates: list[str]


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
