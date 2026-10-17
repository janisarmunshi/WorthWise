"""Envelope budgeting DTOs. See app.services.envelope for the activity/available/to_budget math —
none of those figures are stored; only ``allocated``/``carryover_mode``/``hold_for_next_month`` are.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import AccountType, CarryoverMode
from app.schemas.common import ORMModel


class CategoryBudgetSet(BaseModel):
    """Upsert payload for PUT /category-budgets/{account_id}."""

    allocated: Decimal = Field(default=Decimal("0"))
    carryover_mode: CarryoverMode = CarryoverMode.rollover
    hold_for_next_month: bool = False


class CategoryBudgetRead(ORMModel):
    account_id: uuid.UUID
    account_code: str
    account_name: str
    account_type: AccountType
    period: str
    allocated: Decimal
    carryover_mode: CarryoverMode
    hold_for_next_month: bool
    activity: Decimal
    available: Decimal


class BudgetSummaryRead(ORMModel):
    period: str
    to_budget: Decimal
