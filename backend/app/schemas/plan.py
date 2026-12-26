"""Monthly plan DTOs. Amounts are strings of decimals; a missing figure is ``None``."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.report import MissingRate

PERIOD = r"^\d{4}-(0[1-9]|1[0-2])$"


class PlanRowRead(BaseModel):
    account_id: uuid.UUID
    kind: Literal["income", "expense"]
    original: Decimal | None  # what the month was saved with; None for months not yet saved
    projected: Decimal | None  # the current figure
    source: Literal["yours", "recurring", "average", "none"]
    edited: bool
    actual: Decimal
    difference: Decimal | None  # spending: projected - actual; income: actual - projected
    archived: bool


class Figures(BaseModel):
    original: Decimal | None
    projected: Decimal | None
    actual: Decimal
    difference: Decimal | None


class PlanTotals(BaseModel):
    income: Figures
    spending: Figures


class NetFigures(BaseModel):
    original: Decimal | None
    projected: Decimal | None
    actual: Decimal


class PlanLimit(BaseModel):
    budget_id: uuid.UUID
    amount: Decimal
    carry_forward: bool
    spent: Decimal | None


class PlanRead(BaseModel):
    project_id: uuid.UUID
    period: str
    currency: str
    state: Literal["saved", "estimate", "actual_only"]
    rows: list[PlanRowRead]
    totals: PlanTotals
    net: NetFigures
    limit: PlanLimit | None
    missing_rates: list[MissingRate] = []
    planning_since: str | None  # the project's first saved month


class PlanFigureUpdate(BaseModel):
    period: str = Field(pattern=PERIOD)
    amount: Decimal = Field(ge=0, max_digits=16, decimal_places=4)
    this_month_only: bool = False


class OrgFigures(BaseModel):
    original: Decimal | None
    projected: Decimal | None
    actual: Decimal


class OrgProjectRead(BaseModel):
    project_id: uuid.UUID
    name: str
    currency: str
    state: Literal["saved", "estimate", "actual_only"]
    income: OrgFigures | None  # None when a needed rate is missing
    spending: OrgFigures | None
    missing_rates: list[MissingRate] = []


class OrgTotals(BaseModel):
    income: OrgFigures
    spending: OrgFigures


class OrgLimitRead(BaseModel):
    budget_id: uuid.UUID
    name: str
    amount: Decimal
    carry_forward: bool
    spent: Decimal | None


class OrgPlanRead(BaseModel):
    period: str
    currency: str
    projects: list[OrgProjectRead]
    totals: OrgTotals
    limits: list[OrgLimitRead]


class CashFlowMonth(BaseModel):
    month: str
    kind: Literal["past", "current", "future"]
    starts_with: Decimal
    actual_in: Decimal | None
    actual_out: Decimal | None
    projected_in: Decimal | None
    projected_out: Decimal | None
    loan_principal: Decimal | None
    ends_with_actual: Decimal | None
    ends_with_projected: Decimal | None


class CashFlowRead(BaseModel):
    currency: str
    project_id: uuid.UUID | None
    months: list[CashFlowMonth]
    missing_rates: list[MissingRate] = []
