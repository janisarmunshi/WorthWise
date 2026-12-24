"""Envelope budgeting endpoints. See app.services.envelope for the activity/available/to_budget
math — this router only persists ``allocated``/``carryover_mode``/``hold_for_next_month`` and
attaches the computed figures to each response.
"""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_household, require_permission
from app.models.account import Account
from app.models.category_budget import CategoryBudget
from app.models.enums import AccountType
from app.schemas.category_budget import BudgetSummaryRead, CategoryBudgetRead, CategoryBudgetSet
from app.services.account_visibility import hidden_account_ids
from app.services.envelope import compute_envelopes, compute_to_budget

router = APIRouter(tags=["category-budgets"])

_PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _validate_period(period: str) -> str:
    if not _PERIOD_RE.match(period):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="period must be 'YYYY-MM'")
    return period


@router.get("/category-budgets", response_model=list[CategoryBudgetRead])
async def list_category_budgets(
    period: str = Query(...),
    ctx: RequestContext = Depends(require_household),
) -> list[CategoryBudgetRead]:
    _validate_period(period)
    if not ctx.sees_org_wide:
        # envelope allocations are organization-wide, so a project nominee gets none
        return []
    envelopes = await compute_envelopes(
        ctx.db, household_id=ctx.household_id, period=period, view=await ctx.balance_view()
    )
    hidden = await hidden_account_ids(ctx)  # categories used only in projects they can't open
    return [
        CategoryBudgetRead(
            account_id=e.account_id,
            account_code=ctx.shown_code(e.account_code),
            account_name=e.account_name,
            account_type=e.account_type,
            period=e.period,
            allocated=e.allocated,
            carryover_mode=e.carryover_mode,
            hold_for_next_month=e.hold_for_next_month,
            activity=e.activity,
            available=e.available,
        )
        for e in envelopes
        if e.account_id not in hidden
    ]


@router.get("/budget-summary", response_model=BudgetSummaryRead)
async def get_budget_summary(
    period: str = Query(...),
    ctx: RequestContext = Depends(require_household),
) -> BudgetSummaryRead:
    _validate_period(period)
    if not ctx.sees_org_wide:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="budget summary requires access to all projects",
        )
    to_budget = await compute_to_budget(
        ctx.db, household_id=ctx.household_id, period=period, view=await ctx.balance_view()
    )
    return BudgetSummaryRead(period=period, to_budget=to_budget)


@router.put("/category-budgets/{account_id}", response_model=CategoryBudgetRead)
async def set_category_budget(
    account_id: uuid.UUID,
    payload: CategoryBudgetSet,
    period: str = Query(...),
    ctx: RequestContext = Depends(require_permission("budget.manage")),
) -> CategoryBudgetRead:
    _validate_period(period)

    account_result = await ctx.db.execute(
        select(Account).where(
            Account.id == account_id,
            Account.household_id == ctx.household_id,
            Account.type.in_([AccountType.expense, AccountType.income]),
        )
    )
    account = account_result.scalar_one_or_none()
    if account is None or account.id in await hidden_account_ids(ctx):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="account not found or is not an expense/income category",
        )

    existing_result = await ctx.db.execute(
        select(CategoryBudget).where(
            CategoryBudget.household_id == ctx.household_id,
            CategoryBudget.account_id == account_id,
            CategoryBudget.period == period,
        )
    )
    row = existing_result.scalar_one_or_none()
    if row is None:
        row = CategoryBudget(household_id=ctx.household_id, account_id=account_id, period=period)
        ctx.db.add(row)

    row.allocated = payload.allocated
    row.carryover_mode = payload.carryover_mode
    row.hold_for_next_month = payload.hold_for_next_month
    await ctx.db.flush()

    envelopes = await compute_envelopes(
        ctx.db, household_id=ctx.household_id, period=period, view=await ctx.balance_view()
    )
    envelope = next(e for e in envelopes if e.account_id == account_id)
    return CategoryBudgetRead(
        account_id=envelope.account_id,
        account_code=ctx.shown_code(envelope.account_code),
        account_name=envelope.account_name,
        account_type=envelope.account_type,
        period=envelope.period,
        allocated=envelope.allocated,
        carryover_mode=envelope.carryover_mode,
        hold_for_next_month=envelope.hold_for_next_month,
        activity=envelope.activity,
        available=envelope.available,
    )
