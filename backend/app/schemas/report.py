"""Report DTOs. One tabular shape serves every statement."""

from __future__ import annotations

import uuid
from datetime import date
from datetime import date as Date  # alias: a field named ``date`` shadows the type in class bodies
from decimal import Decimal

from pydantic import BaseModel


class MissingRate(BaseModel):
    from_currency: str
    to_currency: str
    on_date: date


class ReportColumn(BaseModel):
    key: str
    label: str
    kind: str  # period | total | project | currency | compare | change | change_pct | debit | credit | in | out | net
    currency: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    project_id: uuid.UUID | None = None
    #: which part of the amounts the column shows; ``None`` for change columns
    part: str | None = None  # primary | secondary | total
    #: the key of the column the part belongs to
    group: str | None = None


class DrillRef(BaseModel):
    """Everything ``/reports/entries`` needs to list the lines behind a figure."""

    account_id: uuid.UUID | None = None
    include_descendants: bool = True
    account_type: str | None = None
    date_from: date | None = None
    date_to: date
    basis: str = "movement"  # movement | closing | surplus | fx_diff
    cash_only: bool = False
    side: str | None = None  # cash flow: in | out
    payee_key: str | None = None
    project_id: uuid.UUID | None = None
    txn_currency: str | None = None


class ReportRow(BaseModel):
    key: str
    label: str
    kind: str  # account | direct | total | computed | surplus | fx_diff
    section: str
    depth: int = 1
    account_id: uuid.UUID | None = None
    has_children: bool = False
    #: the values are percentages
    percent: bool = False
    values: list[Decimal | None]
    drill: list[DrillRef | None]


class ReportMeta(BaseModel):
    report: str
    currency: str | None
    currency_view: str
    restricted: bool
    complete: bool
    missing_rates: list[MissingRate] = []


class ReportResponse(ReportMeta):
    columns: list[ReportColumn] = []
    rows: list[ReportRow] = []
    balanced: bool | None = None


class NetWorthPoint(BaseModel):
    date: Date
    assets: Decimal
    liabilities: Decimal
    net_worth: Decimal


class NetWorthSeries(BaseModel):
    key: str
    label: str
    currency: str | None
    points: list[NetWorthPoint]


class NetWorthReport(ReportResponse):
    series: list[NetWorthSeries] = []


class MonthAmount(BaseModel):
    month: str
    column: str
    amount: Decimal


class AnalysisReport(ReportResponse):
    #: per row key, the share of the first column's total in percent
    shares: dict[str, Decimal] = {}
    monthly: list[MonthAmount] = []


class CalendarDay(BaseModel):
    date: Date
    income: Decimal
    expense: Decimal


class CalendarReport(ReportMeta):
    days: list[CalendarDay] = []


class EntryRow(BaseModel):
    transaction_id: uuid.UUID
    date: Date
    project_id: uuid.UUID
    project_name: str
    description: str | None
    payee: str | None
    account_id: uuid.UUID
    account_name: str
    other_accounts: str
    currency: str
    primary: Decimal
    secondary: Decimal
    amount: Decimal
    converted_primary: Decimal | None
    converted_secondary: Decimal | None
    converted: Decimal | None


class CurrencySubtotal(BaseModel):
    currency: str
    primary: Decimal
    secondary: Decimal
    amount: Decimal


class EntriesReport(ReportMeta):
    entries: list[EntryRow] = []
    subtotals: list[CurrencySubtotal] = []
    total_primary: Decimal | None = None
    total_secondary: Decimal | None = None
    total: Decimal | None = None
    total_entries: int = 0


class FxDifferenceRow(BaseModel):
    currency: str
    balance: Decimal
    at_movement: Decimal
    at_closing: Decimal
    difference: Decimal


class FxDifferenceReport(ReportMeta):
    rows: list[FxDifferenceRow] = []
    total: Decimal | None = None


class RevaluationRow(BaseModel):
    account_id: uuid.UUID
    code: str
    name: str
    type: str
    currency: str
    # the balance in its own currency
    balance: Decimal
    # in the reporting currency: at the rates of the days entries were made, and at the report date's rate
    booked: Decimal | None
    rate: Decimal | None
    worth_now: Decimal | None
    # unrealised exchange gain (positive) or loss (negative); None when a rate is missing
    gain: Decimal | None


class RevaluationReport(BaseModel):
    currency: str
    date_to: date
    rows: list[RevaluationRow]
    gain_on_assets: Decimal
    gain_on_liabilities: Decimal
    total_gain: Decimal
    missing_rates: list[MissingRate]
