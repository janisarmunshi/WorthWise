"""Loan DTOs."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class LoanIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    lender: str | None = Field(default=None, max_length=200)
    project_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    # what is still owed now, the yearly interest rate in percent, and the months left to pay
    principal: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    annual_rate: Decimal = Field(ge=0, le=100, max_digits=9, decimal_places=4)
    tenure_months: int = Field(ge=1, le=600)
    first_due: date
    # given when the lender fixes it; otherwise worked out from the rate and tenure
    emi: Decimal | None = Field(default=None, gt=0, max_digits=20, decimal_places=4)
    loan_account_id: uuid.UUID
    interest_account_id: uuid.UUID
    pay_account_id: uuid.UUID
    # a new loan: record the money arriving in the paying account on this date
    disbursed_on: date | None = None


class PrepayIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    on: date
    mode: Literal["reduce_tenure", "reduce_emi"] = "reduce_tenure"


class InstallmentRead(BaseModel):
    id: uuid.UUID
    number: int
    due_date: date
    principal: Decimal
    interest: Decimal
    total: Decimal
    balance_after: Decimal
    status: str
    transaction_id: uuid.UUID | None
    last_error: str | None


class LoanRead(BaseModel):
    id: uuid.UUID
    name: str
    lender: str | None
    project_id: uuid.UUID
    currency: str
    principal: Decimal
    annual_rate: Decimal
    tenure_months: int
    first_due: date
    emi: Decimal
    loan_account_id: uuid.UUID
    interest_account_id: uuid.UUID
    pay_account_id: uuid.UUID
    active: bool
    outstanding: Decimal
    paid_installments: int
    remaining_installments: int
    next_due: date | None
    total_interest_left: Decimal


class LoanDetail(LoanRead):
    installments: list[InstallmentRead]


class RunLoans(BaseModel):
    posted: int
