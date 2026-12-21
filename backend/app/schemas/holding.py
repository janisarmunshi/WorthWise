"""Holding DTOs."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.holding import DEPOSIT_KINDS

Kind = Literal[
    "stock", "mutual_fund", "bond", "crypto", "fixed_deposit", "recurring_deposit", "retirement", "gold", "property", "vehicle", "other"
]
TradeKind = Literal["buy", "sell", "dividend", "bonus"]
PriceSource = Literal["amfi", "coingecko"]
Compounding = Literal["monthly", "quarterly", "half_yearly", "yearly"]
InterestMode = Literal["kept", "paid_monthly", "paid_quarterly"]


class DepositIn(BaseModel):
    """The terms of a fixed or recurring deposit, sent with the holding that carries them."""

    deposit_ref: str | None = Field(default=None, max_length=200)
    start_date: date
    maturity_date: date
    rate: Decimal = Field(gt=0, le=50, max_digits=7, decimal_places=3)
    compounding: Compounding = "quarterly"
    interest_mode: InterestMode = "kept"
    # the FD's principal, or the RD's first instalment; for a running deposit, today's balance
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    instalment: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=4)
    pay_account_id: uuid.UUID | None = None
    # a deposit already under way: `amount` is today's balance, which is also what counts as put in
    running: bool = False

    @model_validator(mode="after")
    def _check(self) -> "DepositIn":
        if self.maturity_date <= self.start_date:
            raise ValueError("the maturity date must be after the start date")
        if not self.running and self.pay_account_id is None:
            raise ValueError("choose the account the deposit is paid from")
        if self.interest_mode != "kept" and self.pay_account_id is None:
            raise ValueError("choose the account the interest is paid to")
        return self


class ConfirmIn(BaseModel):
    """What the bank actually paid for a round of interest or the maturity."""

    # defaults to the event's due date
    on: date | None = None
    # what reached the deposit or the bank, after TDS
    amount: Decimal = Field(ge=0, max_digits=20, decimal_places=2)
    tds: Decimal = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=2)
    # maturity and closing: where the money goes (the deposit's pay account when blank), and how much
    # of it goes into a new deposit on `new_terms` (whose amount, start date and pay account are ignored)
    pay_account_id: uuid.UUID | None = None
    renew: Decimal = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=2)
    new_terms: DepositIn | None = None

    @model_validator(mode="after")
    def _check_renewal(self) -> "ConfirmIn":
        if self.renew > self.amount:
            raise ValueError("you can renew at most what the bank paid")
        if self.renew > 0 and self.new_terms is None:
            raise ValueError("give the renewed deposit's rate, term and interest mode")
        return self


class CloseIn(ConfirmIn):
    """Closing a deposit before it matures."""

    on: date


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
    deposit: DepositIn | None = None

    @model_validator(mode="after")
    def _check_deposit(self) -> "HoldingIn":
        if self.deposit is None:
            return self
        if self.kind not in DEPOSIT_KINDS:
            raise ValueError("deposit terms are only for fixed and recurring deposits")
        if self.kind == "recurring_deposit" and self.deposit.instalment is None:
            raise ValueError("a recurring deposit needs its monthly instalment")
        if self.kind == "recurring_deposit" and self.deposit.pay_account_id is None:
            raise ValueError("a recurring deposit needs the account its instalments are paid from")
        if self.kind == "fixed_deposit" and self.deposit.instalment is not None:
            raise ValueError("a fixed deposit has no instalment")
        return self


class DepositTermsUpdate(BaseModel):
    """Terms that can change on a running deposit; only the fields sent change. The waiting schedule is planned again.

    Sent to a plain fixed or recurring deposit holding (one with no terms yet), they give it its terms: rate and
    maturity date are then needed, and ``start_date`` (default today) is the only time it is taken."""

    deposit_ref: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    rate: Decimal | None = Field(default=None, gt=0, le=50, max_digits=7, decimal_places=3)
    maturity_date: date | None = None
    compounding: Compounding | None = None
    interest_mode: InterestMode | None = None
    instalment: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=4)
    pay_account_id: uuid.UUID | None = None
    # only when the terms are first added: what the bank shows today, so interest added before is booked
    balance_today: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=4)

    @model_validator(mode="after")
    def _check(self) -> "DepositTermsUpdate":
        for name in ("rate", "maturity_date", "compounding", "interest_mode"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} can't be cleared")
        return self


class HoldingUpdate(BaseModel):
    """Only the fields sent change; send null to clear one."""

    notes: str | None = Field(default=None, max_length=1000)
    symbol: str | None = Field(default=None, max_length=40)
    depreciation_rate: Decimal | None = Field(default=None, gt=0, le=100, max_digits=6, decimal_places=3)
    nominee_name: str | None = Field(default=None, max_length=200)
    price_source: PriceSource | None = None
    deposit: DepositTermsUpdate | None = None


class RunDeposits(BaseModel):
    posted: int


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


class EventRead(BaseModel):
    id: uuid.UUID
    kind: str
    due_date: date
    expected: Decimal
    status: str
    amount: Decimal | None = None
    tds: Decimal | None = None
    transaction_id: uuid.UUID | None = None
    last_error: str | None = None
    # waiting and past its due date
    overdue: bool = False


class DepositUpcoming(BaseModel):
    holding_id: uuid.UUID
    holding_name: str
    event_id: uuid.UUID
    kind: str
    due_date: date
    expected: Decimal
    currency: str
    overdue: bool
    last_error: str | None = None


class DepositRead(BaseModel):
    deposit_ref: str | None
    start_date: date | None
    maturity_date: date | None
    schedule_from: date | None
    rate: Decimal | None
    compounding: str | None
    interest_mode: str | None
    instalment: Decimal | None
    pay_account_id: uuid.UUID | None
    # principal plus confirmed interest, minus what was paid out: what the ledger account holds
    book_balance: Decimal
    principal: Decimal
    closed_on: date | None
    renewed_from_id: uuid.UUID | None
    next_event: EventRead | None = None
    # waiting interest or maturity events that are due today or earlier
    waiting_to_confirm: int = 0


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
    deposit: DepositRead | None = None


class HoldingDetail(HoldingRead):
    trades: list[TradeRead]
    prices: list[PriceRead]
    documents: list[DocumentRead] = []
    events: list[EventRead] = []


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
