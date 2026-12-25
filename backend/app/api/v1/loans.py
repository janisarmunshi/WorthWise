"""Loans: set one up from its rate and tenure, follow the amortisation schedule, prepay."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, func, select

from app.api.deps import RequestContext, require_any_permission, require_permission
from app.models.account import Account
from app.models.enums import AccountType, TransactionStatus
from app.models.loan import Loan, LoanInstallment
from app.models.project import Project
from app.schemas.loan import (
    InstallmentRead,
    LoanDetail,
    LoanIn,
    LoanRead,
    PrepayIn,
    RunLoans,
)
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.currencies import assert_known_currency
from app.services.headings import assert_posting_accounts
from app.services.loans import build_schedule, emi_for, money, post_due, prepaid_schedule
from app.services.recurrence import first_index_after
from app.services.txn_lifecycle import assert_account_currencies

router = APIRouter(tags=["loans"])
VIEW = require_any_permission("transaction.create", "report.view")


def _today() -> date:
    return date.today()


def _422(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


async def _get(ctx: RequestContext, loan_id: uuid.UUID) -> Loan:
    loan = (
        await ctx.db.execute(select(Loan).where(Loan.id == loan_id, Loan.household_id == ctx.household_id))
    ).scalar_one_or_none()
    if loan is None or not _visible(ctx, loan):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="loan not found")
    return loan


def _visible(ctx: RequestContext, loan: Loan) -> bool:
    """Someone who only views sees a loan where they also see the project's full amounts."""
    if not ctx.can_access_project(loan.project_id):
        return False
    return ctx.has_permission("transaction.create") or ctx.sees_full_amounts(loan.project_id)


def _require_full_write(ctx: RequestContext, project_id: uuid.UUID) -> None:
    """Creating, prepaying, skipping or deleting a loan: write access and its full amounts."""
    ctx.require_project_write(project_id)
    if not ctx.sees_full_amounts(project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="loans need access to the full amounts of the project")


async def _installments(ctx: RequestContext, loan: Loan) -> list[LoanInstallment]:
    return list(
        (
            await ctx.db.execute(
                select(LoanInstallment).where(LoanInstallment.loan_id == loan.id).order_by(LoanInstallment.number)
            )
        ).scalars()
    )


def _summary(loan: Loan, rows: list[LoanInstallment]) -> LoanRead:
    done = [r for r in rows if r.status in ("posted", "skipped")]
    left = [r for r in rows if r.status == "scheduled"]
    outstanding = done[-1].balance_after if done else loan.principal
    return LoanRead(
        id=loan.id, name=loan.name, lender=loan.lender, project_id=loan.project_id, currency=loan.currency,
        principal=loan.principal, annual_rate=loan.annual_rate, tenure_months=loan.tenure_months,
        first_due=loan.first_due, emi=loan.emi, loan_account_id=loan.loan_account_id,
        interest_account_id=loan.interest_account_id, pay_account_id=loan.pay_account_id, active=loan.active,
        outstanding=outstanding, paid_installments=len([r for r in done if r.status == "posted"]),
        remaining_installments=len(left), next_due=left[0].due_date if left else None,
        total_interest_left=sum((r.interest for r in left), Decimal(0)),
    )


async def _check_accounts(ctx: RequestContext, p: LoanIn, currency: str) -> None:
    ids = {p.loan_account_id, p.interest_account_id, p.pay_account_id}
    found = {
        a.id: a
        for a in (
            await ctx.db.execute(select(Account).where(Account.id.in_(ids), Account.household_id == ctx.household_id))
        ).scalars()
    }
    if ids - found.keys():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="unknown account")
    if found[p.loan_account_id].type is not AccountType.liability:
        raise _422("the loan account must be a liability, for example one under 2200 Loans")
    if found[p.interest_account_id].type is not AccountType.expense:
        raise _422("the interest account must be an expense, for example 5700 Loan Interest")
    if found[p.pay_account_id].type not in (AccountType.asset, AccountType.liability):
        raise _422("pay the installments from a bank, cash or card account")
    await assert_posting_accounts(ctx.db, household_id=ctx.household_id, account_ids=ids)
    await assert_account_currencies(ctx, ids, currency)


@router.get("/loans", response_model=list[LoanRead])
async def list_loans(ctx: RequestContext = Depends(VIEW)) -> list[LoanRead]:
    loans = (
        await ctx.db.execute(select(Loan).where(Loan.household_id == ctx.household_id).order_by(Loan.name))
    ).scalars().all()
    out = []
    for loan in loans:
        if _visible(ctx, loan):
            out.append(_summary(loan, await _installments(ctx, loan)))
    return out


@router.post("/loans", response_model=LoanDetail, status_code=status.HTTP_201_CREATED)
async def create_loan(
    payload: LoanIn, ctx: RequestContext = Depends(require_permission("transaction.create"))
) -> LoanDetail:
    from app.api.v1.transactions import create_transaction

    project = (
        await ctx.db.execute(
            select(Project).where(Project.id == payload.project_id, Project.household_id == ctx.household_id, Project.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    _require_full_write(ctx, project.id)
    currency = await assert_known_currency(ctx.db, payload.currency)
    await _check_accounts(ctx, payload, currency)
    emi = money(payload.emi) if payload.emi else emi_for(payload.principal, payload.annual_rate, payload.tenure_months)
    try:
        rows = build_schedule(
            payload.principal, payload.annual_rate, emi, payload.first_due,
            target_rows=None if payload.emi else payload.tenure_months,
        )
    except ValueError as exc:
        raise _422(str(exc)) from exc

    loan = Loan(
        household_id=ctx.household_id, project_id=project.id, name=payload.name, lender=payload.lender,
        currency=currency, principal=payload.principal, annual_rate=payload.annual_rate,
        tenure_months=payload.tenure_months, first_due=payload.first_due, emi=emi,
        loan_account_id=payload.loan_account_id, interest_account_id=payload.interest_account_id,
        pay_account_id=payload.pay_account_id, active=True, created_by=ctx.user.id,
    )
    ctx.db.add(loan)
    await ctx.db.flush()
    for r in rows:
        ctx.db.add(LoanInstallment(
            household_id=ctx.household_id, loan_id=loan.id, number=r.number, due_date=r.due_date,
            principal=r.principal, interest=r.interest, balance_after=r.balance_after, status="scheduled",
        ))
    await ctx.db.flush()
    if payload.disbursed_on:
        await create_transaction(
            TransactionCreate(
                project_id=project.id, date=payload.disbursed_on, currency=currency, status=TransactionStatus.posted,
                description=f"Loan received: {payload.name}",
                lines=[
                    TransactionLineInput(account_id=payload.pay_account_id, direction="debit", amount=payload.principal),
                    TransactionLineInput(account_id=payload.loan_account_id, direction="credit", amount=payload.principal),
                ],
            ),
            ctx,
        )
    # installments already due (a loan entered part-way through) are made now
    await post_due(ctx, _today())
    return await _detail(ctx, loan)


async def _detail(ctx: RequestContext, loan: Loan) -> LoanDetail:
    await ctx.db.refresh(loan)
    rows = await _installments(ctx, loan)
    base = _summary(loan, rows)
    return LoanDetail(
        **base.model_dump(),
        installments=[
            InstallmentRead(
                id=r.id, number=r.number, due_date=r.due_date, principal=r.principal, interest=r.interest,
                total=r.principal + r.interest, balance_after=r.balance_after, status=r.status,
                transaction_id=r.transaction_id, last_error=r.last_error,
            )
            for r in rows
        ],
    )


@router.get("/loans/{loan_id}", response_model=LoanDetail)
async def get_loan(loan_id: uuid.UUID, ctx: RequestContext = Depends(VIEW)) -> LoanDetail:
    return await _detail(ctx, await _get(ctx, loan_id))


@router.post("/loans/{loan_id}/prepay", response_model=LoanDetail)
async def prepay(
    loan_id: uuid.UUID, payload: PrepayIn, ctx: RequestContext = Depends(require_permission("transaction.create"))
) -> LoanDetail:
    """Pay part of the principal early, then shorten the loan or lower the EMI."""
    from app.api.v1.transactions import create_transaction

    loan = await _get(ctx, loan_id)
    _require_full_write(ctx, loan.project_id)
    rows = await _installments(ctx, loan)
    scheduled = [r for r in rows if r.status == "scheduled"]
    done = [r for r in rows if r.status in ("posted", "skipped")]
    if not scheduled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this loan is already paid off")
    outstanding = done[-1].balance_after if done else loan.principal
    if payload.amount > outstanding:
        raise _422(f"the prepayment is more than the {outstanding} still owed")
    first_unpaid = scheduled[0]
    index = first_index_after(loan.first_due, "monthly", 1, first_unpaid.due_date) - 1
    try:
        emi, new_rows = prepaid_schedule(
            outstanding, loan.annual_rate, payload.amount, payload.mode, current_emi=loan.emi,
            remaining=len(scheduled), next_due=first_unpaid.due_date, first_number=first_unpaid.number,
            due_index_from=index, first_due=loan.first_due,
        )
    except ValueError as exc:
        raise _422(str(exc)) from exc
    # the money leaves first: if it cannot be posted, nothing changes
    await create_transaction(
        TransactionCreate(
            project_id=loan.project_id, date=payload.on, currency=loan.currency, status=TransactionStatus.posted,
            description=f"Loan prepayment: {loan.name}",
            lines=[
                TransactionLineInput(account_id=loan.loan_account_id, direction="debit", amount=payload.amount),
                TransactionLineInput(account_id=loan.pay_account_id, direction="credit", amount=payload.amount),
            ],
        ),
        ctx,
    )
    await ctx.db.execute(delete(LoanInstallment).where(LoanInstallment.loan_id == loan.id, LoanInstallment.status == "scheduled"))
    for r in new_rows:
        ctx.db.add(LoanInstallment(
            household_id=ctx.household_id, loan_id=loan.id, number=r.number, due_date=r.due_date,
            principal=r.principal, interest=r.interest, balance_after=r.balance_after, status="scheduled",
        ))
    loan.emi = emi
    if not new_rows:
        loan.active = False
    await ctx.db.flush()
    return await _detail(ctx, loan)


@router.post("/loans/{loan_id}/installments/{installment_id}/skip", response_model=LoanDetail)
async def skip_installment(
    loan_id: uuid.UUID, installment_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))
) -> LoanDetail:
    """Mark the next installment as handled outside CountPanda (already in the books another way)."""
    loan = await _get(ctx, loan_id)
    _require_full_write(ctx, loan.project_id)
    rows = await _installments(ctx, loan)
    nxt = next((r for r in rows if r.status == "scheduled"), None)
    if nxt is None or nxt.id != installment_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="only the next installment can be skipped")
    nxt.status = "skipped"
    await ctx.db.flush()
    return await _detail(ctx, loan)


@router.post("/loans/run-due", response_model=RunLoans)
async def run_due(ctx: RequestContext = Depends(require_permission("transaction.create"))) -> RunLoans:
    return RunLoans(posted=await post_due(ctx, _today()))


@router.delete("/loans/{loan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_loan(loan_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> Response:
    """Remove a loan and its schedule. Entries already posted stay in the books."""
    loan = await _get(ctx, loan_id)
    _require_full_write(ctx, loan.project_id)
    await ctx.db.delete(loan)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
