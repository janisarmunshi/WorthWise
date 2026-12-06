"""Loan arithmetic and posting of installments.

Interest is charged monthly on the balance left (reducing balance): ``rate / 12`` of the balance
each month. The EMI is the level payment that clears the loan in the given number of months, and
the last installment is adjusted so the balance ends at exactly zero.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import select

from app.api.deps import RequestContext
from app.models.enums import TransactionStatus
from app.models.loan import Loan, LoanInstallment
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.recurrence import occurrence

log = logging.getLogger(__name__)

CENT = Decimal("0.01")
MAX_MONTHS = 600


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def monthly_rate(annual_rate: Decimal) -> Decimal:
    return annual_rate / Decimal(1200)


def emi_for(principal: Decimal, annual_rate: Decimal, months: int) -> Decimal:
    """The level monthly payment: ``P r (1+r)^n / ((1+r)^n - 1)``, or ``P / n`` with no interest."""
    if months <= 0:
        raise ValueError("tenure must be at least one month")
    r = monthly_rate(annual_rate)
    if r == 0:
        return money(principal / months)
    growth = (1 + r) ** months
    return money(principal * r * growth / (growth - 1))


@dataclass(frozen=True)
class Row:
    number: int
    due_date: date
    principal: Decimal
    interest: Decimal
    balance_after: Decimal

    @property
    def total(self) -> Decimal:
        return self.principal + self.interest


def build_schedule(
    balance: Decimal, annual_rate: Decimal, emi: Decimal, first_due: date, *,
    first_number: int = 1, max_rows: int = MAX_MONTHS, due_index_from: int = 0, target_rows: int | None = None,
) -> list[Row]:
    """Installments until the balance is cleared at ``emi`` a month (the last one adjusted).

    ``due_index_from`` is the month offset (from ``first_due``) of the first row, so a schedule can
    be rebuilt part-way through without moving the day of the month. With ``target_rows`` the last
    of them takes whatever cents the rounding left, so the loan ends on time.
    """
    r = monthly_rate(annual_rate)
    rows: list[Row] = []
    bal = money(balance)
    for i in range(max_rows):
        if bal <= 0:
            break
        interest = money(bal * r)
        if emi <= interest and r > 0:
            raise ValueError("the payment does not even cover the interest, so the loan would never end")
        principal = min(bal, money(emi - interest))
        # the last row carries any rounding left over
        if bal - principal <= CENT or (target_rows is not None and i == target_rows - 1):
            principal = bal
        bal = money(bal - principal)
        rows.append(Row(first_number + i, occurrence(first_due, "monthly", 1, due_index_from + i), principal, interest, bal))
    if bal > 0:
        raise ValueError("the loan is not cleared within 50 years at this payment")
    return rows


def prepaid_schedule(
    outstanding: Decimal, annual_rate: Decimal, amount: Decimal, mode: str, *, current_emi: Decimal,
    remaining: int, next_due: date, first_number: int, due_index_from: int, first_due: date,
) -> tuple[Decimal, list[Row]]:
    """The new EMI and rows after paying ``amount`` off the balance now."""
    left = money(outstanding - amount)
    if left < 0:
        raise ValueError("the prepayment is more than what is owed")
    if left == 0:
        return current_emi, []
    emi = current_emi if mode == "reduce_tenure" else emi_for(left, annual_rate, max(remaining, 1))
    rows = build_schedule(
        left, annual_rate, emi, first_due, first_number=first_number, due_index_from=due_index_from,
        target_rows=max(remaining, 1) if mode == "reduce_emi" else None,
    )
    return emi, rows


def reason(exc: HTTPException) -> str:
    return exc.detail if isinstance(exc.detail, str) else str(exc.detail)


async def post_installment(ctx: RequestContext, loan: Loan, inst: LoanInstallment) -> bool:
    """Make the transaction for one installment. On failure the reason is kept and False returned."""
    from app.api.v1.transactions import create_transaction

    lines = []
    if inst.principal > 0:
        lines.append(TransactionLineInput(account_id=loan.loan_account_id, direction="debit", amount=inst.principal))
    if inst.interest > 0:
        lines.append(TransactionLineInput(account_id=loan.interest_account_id, direction="debit", amount=inst.interest))
    lines.append(TransactionLineInput(account_id=loan.pay_account_id, direction="credit", amount=inst.principal + inst.interest))
    payload = TransactionCreate(
        project_id=loan.project_id, date=inst.due_date, currency=loan.currency, status=TransactionStatus.posted,
        description=f"Loan EMI {inst.number}: {loan.name}",
        notes=f"Principal {inst.principal}, interest {inst.interest}. Balance after: {inst.balance_after}.",
        lines=lines,
    )
    try:
        async with ctx.db.begin_nested():
            made = await create_transaction(payload, ctx)
    except HTTPException as exc:
        inst.last_error = reason(exc)[:500]
        return False
    inst.status = "posted"
    inst.transaction_id = made.id
    inst.last_error = None
    return True


async def post_due(ctx: RequestContext, today: date) -> int:
    """Post every scheduled installment due on or before ``today``; returns how many were made."""
    rows = (
        await ctx.db.execute(
            select(LoanInstallment, Loan)
            .join(Loan, Loan.id == LoanInstallment.loan_id)
            .where(
                LoanInstallment.household_id == ctx.household_id,
                LoanInstallment.status == "scheduled",
                LoanInstallment.due_date <= today,
                Loan.active.is_(True),
            )
            .order_by(LoanInstallment.due_date, LoanInstallment.number)
        )
    ).all()
    made = 0
    stuck: set[uuid.UUID] = set()
    for inst, loan in rows:
        if loan.id in stuck or not ctx.can_access_project(loan.project_id):
            continue  # an installment cannot be posted before the one ahead of it
        if await post_installment(ctx, loan, inst):
            made += 1
        else:
            stuck.add(loan.id)
    await ctx.db.flush()
    return made


def stamp() -> datetime:
    return datetime.now(UTC)
