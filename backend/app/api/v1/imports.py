"""CSV transaction import: POST .../preview parses + rule-applies a CSV without writing anything;
POST .../confirm commits the (possibly user-edited) rows as posted transactions.

Each imported row becomes a simple two-line transaction: the source account (asset/liability, the
bank account the CSV came from) on one side, the row's resolved expense/income account on the
other — direction chosen by sign of ``amount`` and each account's ``normal_balance``, mirroring how
a real bank statement line works (a positive amount is money in, negative is money out).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_permission
from app.models.account import Account
from app.models.enums import AccountType, EntryDirection, NormalBalance, SplitMode, TransactionStatus
from app.models.payee import Payee
from app.models.project import Project
from app.models.rule import Rule
from app.models.transaction import Transaction, TransactionLine
from app.schemas.import_transactions import (
    ImportConfirmRequest,
    ImportConfirmResponse,
    ImportPreviewResponse,
    ImportPreviewRow,
)
from app.services.currencies import assert_known_currency
from app.services.headings import heading_detail, heading_ids
from app.services.import_csv import ImportError_, parse_csv
from app.services.ledger import compute_split
from app.services.locks import get_lock_date
from app.services.rates import load_rate_book
from app.services.rules import apply_rules
from app.services.txn_audit import record, summarize
from app.services.txn_lifecycle import assert_account_currencies

router = APIRouter(tags=["import"])


async def _resolve_payee_and_category(ctx: RequestContext, payee_name: str) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """Look up (or note as new) a payee, then run rules against it to suggest a category account."""
    rules_result = await ctx.db.execute(
        select(Rule).where(Rule.household_id == ctx.household_id, Rule.is_active.is_(True))
    )
    rules = list(rules_result.scalars().all())

    payee_result = await ctx.db.execute(
        select(Payee).where(Payee.household_id == ctx.household_id, Payee.name == payee_name)
    )
    payee = payee_result.scalar_one_or_none()

    draft = {"payee_name": payee_name, "account_id": None, "category_account_id": None, "notes": None}
    resolved = apply_rules(draft, rules)
    return (payee.id if payee else None), resolved.get("category_account_id")


@router.post("/transactions/import/preview", response_model=ImportPreviewResponse)
async def preview_import(
    project_id: uuid.UUID = Form(...),
    source_account_id: uuid.UUID = Form(...),
    currency: str = Form(...),
    date_column: str = Form(...),
    amount_column: str = Form(...),
    payee_column: str = Form(...),
    notes_column: str | None = Form(default=None),
    date_format: str = Form(default="%Y-%m-%d"),
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ImportPreviewResponse:
    content = await file.read()
    try:
        parsed_rows = parse_csv(
            content,
            date_column=date_column,
            amount_column=amount_column,
            payee_column=payee_column,
            notes_column=notes_column,
            date_format=date_format,
        )
    except ImportError_ as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    headings = await heading_ids(ctx.db, household_id=ctx.household_id)
    preview_rows = []
    for row in parsed_rows:
        _, category_account_id = await _resolve_payee_and_category(ctx, row.payee_name)
        if category_account_id is not None and uuid.UUID(str(category_account_id)) in headings:
            category_account_id = None  # a rule pointing at a heading must not be suggested
        preview_rows.append(
            ImportPreviewRow(
                row_number=row.row_number,
                date=row.date,
                amount=row.amount,
                payee_name=row.payee_name,
                notes=row.notes,
                account_id=uuid.UUID(category_account_id) if category_account_id else None,
            )
        )

    return ImportPreviewResponse(
        project_id=project_id,
        source_account_id=source_account_id,
        currency=currency.upper(),
        rows=preview_rows,
    )


@router.post("/transactions/import/confirm", response_model=ImportConfirmResponse)
async def confirm_import(
    payload: ImportConfirmRequest,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ImportConfirmResponse:
    project = (
        await ctx.db.execute(
            select(Project).where(
                Project.id == payload.project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    ctx.require_project_write(project.id)

    account_ids = {payload.source_account_id} | {r.account_id for r in payload.rows}
    accounts_result = await ctx.db.execute(
        select(Account).where(Account.id.in_(account_ids), Account.household_id == ctx.household_id)
    )
    accounts_by_id = {a.id: a for a in accounts_result.scalars().all()}
    missing = account_ids - accounts_by_id.keys()
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"unknown account ids: {sorted(str(m) for m in missing)}",
        )

    source_account = accounts_by_id[payload.source_account_id]
    if source_account.type not in (AccountType.asset, AccountType.liability):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="source_account_id must be an asset or liability account")

    # Validate every row before writing anything.
    lock_date = await get_lock_date(ctx.db, household_id=ctx.household_id)
    if lock_date is not None:
        locked = [(i, r.date) for i, r in enumerate(payload.rows, start=1) if r.date <= lock_date]
        if locked:
            listing = ", ".join(f"row {i} ({d.isoformat()})" for i, d in locked)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"books are locked up to {lock_date.isoformat()}: {listing}",
            )
    headings = await heading_ids(ctx.db, household_id=ctx.household_id)
    if source_account.id in headings:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=heading_detail(source_account))
    on_heading = [
        (i, accounts_by_id[r.account_id])
        for i, r in enumerate(payload.rows, start=1)
        if r.account_id in headings
    ]
    if on_heading:
        listing = ", ".join(f"row {i} ({a.code} {a.name})" for i, a in on_heading)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"heading accounts cannot be posted to; post to a sub-account: {listing}",
        )

    currency = await assert_known_currency(ctx.db, payload.currency)
    await assert_account_currencies(ctx, accounts_by_id.keys(), currency)
    rates: list = [None] * len(payload.rows)
    if currency != project.base_currency:
        book = await load_rate_book(ctx.db, ctx.household_id)
        rates = [book.lookup(currency, project.base_currency, r.date) for r in payload.rows]
        missing_rows = [
            (i, r.date) for i, (r, rate) in enumerate(zip(payload.rows, rates), start=1)
            if rate is None
        ]
        if missing_rows:
            listing = ", ".join(f"row {i} ({d.isoformat()})" for i, d in missing_rows)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"no exchange rate for {currency} to {project.base_currency}: {listing}",
            )

    created: list[Transaction] = []
    for row, project_rate in zip(payload.rows, rates):
        category_account = accounts_by_id[row.account_id]

        # A positive amount is money in (source account debited if asset, credited if liability);
        # a negative amount is money out. The category line takes the opposite direction so the
        # transaction balances.
        money_in = row.amount >= 0
        magnitude = abs(row.amount)
        if source_account.normal_balance is NormalBalance.debit:
            source_direction = EntryDirection.debit if money_in else EntryDirection.credit
        else:
            source_direction = EntryDirection.credit if money_in else EntryDirection.debit
        category_direction = EntryDirection.credit if source_direction is EntryDirection.debit else EntryDirection.debit

        # Ensure a payee row exists so future rule-matching/renaming has a stable id to work with.
        payee_result = await ctx.db.execute(
            select(Payee).where(Payee.household_id == ctx.household_id, Payee.name == row.payee_name)
        )
        payee = payee_result.scalar_one_or_none()
        if payee is None:
            payee = Payee(household_id=ctx.household_id, name=row.payee_name)
            ctx.db.add(payee)
            await ctx.db.flush()

        split_source = compute_split(magnitude, mode=SplitMode.none)
        split_category = compute_split(magnitude, mode=SplitMode.none)

        txn = Transaction(
            household_id=ctx.household_id,
            project_id=payload.project_id,
            date=row.date,
            description=row.notes,
            counterparty=row.payee_name,
            payee_id=payee.id,
            currency=currency,
            project_rate=project_rate,
            status=TransactionStatus.posted,
            entered_by=ctx.user.id,
        )
        txn.lines.append(
            TransactionLine(
                account_id=source_account.id,
                direction=source_direction,
                amount=magnitude,
                split_mode=SplitMode.none,
                primary_amount=split_source.primary_amount,
                shadow_amount=split_source.shadow_amount,
                sort_order=0,
            )
        )
        txn.lines.append(
            TransactionLine(
                account_id=category_account.id,
                direction=category_direction,
                amount=magnitude,
                split_mode=SplitMode.none,
                primary_amount=split_category.primary_amount,
                shadow_amount=split_category.shadow_amount,
                sort_order=1,
            )
        )
        ctx.db.add(txn)
        created.append(txn)

    await ctx.db.flush()
    for txn in created:
        await record(
            ctx,
            action="txn.create",
            txn=txn,
            details={
                "date": txn.date.isoformat(),
                "status": txn.status.value,
                "source": "import",
                **summarize(txn.lines),
            },
        )
    return ImportConfirmResponse(created_count=len(created))
