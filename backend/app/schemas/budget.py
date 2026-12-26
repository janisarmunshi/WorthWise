"""Budget DTOs: monthly spending limits for a project or the whole organization."""

from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel
from app.schemas.report import MissingRate


class BudgetCreate(BaseModel):
    """Create a household-owned budget record for one project or the household."""

    project_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="project", min_length=1, max_length=50)
    # Ignored: a budget is in its project's currency (the organisation's without a project).
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    limit_amount: Decimal = Field(default=Decimal("0.00"))
    notes: str | None = Field(default=None, max_length=1000)
    carry_forward: bool = False


class BudgetUpdate(BaseModel):
    limit_amount: Decimal | None = Field(default=None, ge=0)
    carry_forward: bool | None = None


class BudgetRead(ORMModel):
    id: uuid.UUID
    household_id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    kind: str
    currency: str
    period: str
    limit_amount: Decimal
    notes: str | None
    carry_forward: bool = False
    # Actual posted spend against this budget's project + period (see app.services.budgets).
    # Not stored — computed fresh on every read, so posting a pending transaction is reflected
    # immediately on the next GET/POST /budgets. Warn-only: exceeding limit_amount never blocks.
    spent: Decimal | None  # None when a needed exchange rate is missing
    is_over_budget: bool
    missing_rates: list[MissingRate] = []

    @classmethod
    def from_budget(
        cls, budget, *, spent: Decimal | None, missing_rates: list[MissingRate] | None = None
    ) -> BudgetRead:
        return cls(
            id=budget.id,
            household_id=budget.household_id,
            project_id=budget.project_id,
            name=budget.name,
            kind=budget.kind,
            currency=budget.currency,
            period=budget.period,
            limit_amount=budget.limit_amount,
            notes=budget.notes,
            carry_forward=budget.carry_forward,
            spent=spent,
            is_over_budget=spent is not None and spent > budget.limit_amount,
            missing_rates=missing_rates or [],
        )
