"""Report DTOs."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class NetWorthPoint(BaseModel):
    date: date
    assets: Decimal
    liabilities: Decimal
    net_worth: Decimal


class NetWorthAccountSeries(BaseModel):
    account_id: str
    account_name: str
    points: list[Decimal]


class NetWorthReport(BaseModel):
    dates: list[date]
    trend: list[NetWorthPoint]
    by_account: list[NetWorthAccountSeries]


class CashFlowBucket(BaseModel):
    period: str
    income: Decimal
    expense: Decimal


class CashFlowReport(BaseModel):
    buckets: list[CashFlowBucket]


class SpendingByCategory(BaseModel):
    account_id: str
    account_code: str
    account_name: str
    amount: Decimal


class SpendingReport(BaseModel):
    categories: list[SpendingByCategory]
    total: Decimal


class CalendarDay(BaseModel):
    date: date
    income: Decimal
    expense: Decimal


class CalendarReport(BaseModel):
    days: list[CalendarDay]
