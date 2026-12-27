"""CSV transaction import: POST .../preview parses + rule-applies a CSV without writing anything;
POST .../confirm commits the (possibly user-edited) rows as posted transactions.

Each imported row becomes a simple two-line transaction: the source account (asset/liability, the
bank account the CSV came from) on one side, the row's resolved expense/income account on the
other — direction chosen by sign of ``amount`` and each account's ``normal_balance``, mirroring how
a real bank statement line works (a positive amount is money in, negative is money out).
"""

from __future__ import annotations

import uuid
from collections import Counter
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_permission
from app.api.v1 import statement_layouts as layout_api
from app.models.account import Account
from app.models.enums import (
    AccountType,
    EntryDirection,
    NormalBalance,
    SplitMode,
    TransactionStatus,
)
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
from app.services import import_pdf, rate_limit, statement_password
from app.services.account_visibility import assert_visible_accounts, hidden_account_ids
from app.services.balances import view_conditions
from app.services.currencies import assert_known_currency
from app.services.headings import (
    ADVANCE_PAID,
    ADVANCE_RECEIVED,
    assert_not_advance,
    assert_not_exchange,
    heading_detail,
    heading_ids,
)
from app.services.hidden_amounts import full_lines, open_hidden, session_key
from app.services.import_csv import ImportError_, ImportRow, parse_csv
from app.services.import_statements import detect_format, parse_ofx, parse_qif
from app.services.ledger import compute_split
from app.services.locks import get_lock_date
from app.services.rates import load_rate_book
from app.services.rule_visibility import visible_rules
from app.services.rules import apply_rules
from app.services.txn_audit import record, summarize
from app.services.txn_lifecycle import assert_account_currencies

router = APIRouter(tags=["import"])


async def _active_rules(ctx: RequestContext) -> list[Rule]:
    """The active rules this caller may see: an import never runs a rule they can't see."""
    rules_result = await ctx.db.execute(
        select(Rule).where(Rule.household_id == ctx.household_id, Rule.is_active.is_(True))
    )
    return await visible_rules(ctx, rules_result.scalars().all())


def _suggested_category(payee_name: str, rules: list[Rule]) -> uuid.UUID | None:
    """The category account the payee rules suggest for a statement line (no database work)."""
    draft = {
        "payee_name": payee_name, "account_id": None, "category_account_id": None, "notes": None
    }
    return apply_rules(draft, rules).get("category_account_id")


async def _read_pdf(content: bytes, password: str | None, *, saved_used: bool = False) -> import_pdf.PdfStatement:
    """Read a statement in a separate process, killed at the time limit, so a hostile file cannot hold the server."""
    try:
        return await import_pdf.read_statement_isolated(content, password)
    except import_pdf.PasswordNeeded as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "password_needed",
                # a typed password that did not open it; a saved one that did not is told apart
                "wrong": exc.wrong and not saved_used,
                "saved_wrong": exc.wrong and saved_used,
                "message": (
                    "The password saved on this card did not open the statement; enter its password"
                    if saved_used
                    else "That password did not open the statement" if exc.wrong
                    else "This statement is locked; enter its password"
                ),
            },
        ) from None


def _source_direction(source: Account, amount: Decimal) -> EntryDirection:
    """The side of the source account a statement line lands on (positive: money in)."""
    money_in = amount >= 0
    if source.normal_balance is NormalBalance.debit:
        return EntryDirection.debit if money_in else EntryDirection.credit
    return EntryDirection.credit if money_in else EntryDirection.debit


async def _mark_duplicates(
    ctx: RequestContext, source: Account, rows: list[ImportRow]
) -> list[bool]:
    """Which rows are already in the books on the source account.

    A row is a duplicate when the account already has a live entry with the same bank id, or with
    the same date, side and amount. Identical rows in one file are matched one for one, so two
    real coffees on the same day are not both flagged by a single earlier entry.

    Only what the importer can see counts, by the same rules as their balances: entries in
    projects they can open, at full amounts where they see full amounts and visible amounts
    elsewhere. Otherwise a flag would tell them a hidden amount, or that an entry exists.
    """
    if not rows:
        return []
    view = await ctx.balance_view()
    found = await ctx.db.execute(
        select(
            Transaction.date,
            Transaction.reference_no,
            TransactionLine.direction,
            TransactionLine.id,
            TransactionLine.primary_amount,
            TransactionLine.hidden_enc,
            full_lines(view).label("full"),
        )
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .where(
            Transaction.household_id == ctx.household_id,
            Transaction.deleted_at.is_(None),
            Transaction.status != TransactionStatus.void,
            TransactionLine.account_id == source.id,
            Transaction.date >= min(r.date for r in rows),
            Transaction.date <= max(r.date for r in rows),
            *view_conditions(view),
        )
    )
    # the full amount where the importer sees it in full, as the bank statement shows it
    key = None
    existing = []
    for day, ref, direction, line_id, primary, stored, full in found.all():
        if full and stored is not None:
            key = key or session_key(ctx.db)
            primary += open_hidden(key, line_id, stored)
        existing.append((day, ref, direction, primary))
    refs = {ref for _d, ref, _dir, _amt in existing if ref}
    pool: Counter = Counter((d, direction, amt) for d, _ref, direction, amt in existing)
    seen_refs: set[str] = set()
    out: list[bool] = []
    for row in rows:
        if row.external_id and (row.external_id in refs or row.external_id in seen_refs):
            out.append(True)
            continue
        if row.external_id:
            seen_refs.add(row.external_id)
        key = (row.date, _source_direction(source, row.amount), abs(row.amount))
        if pool[key] > 0:
            pool[key] -= 1
            out.append(True)
        else:
            out.append(False)
    return out


async def _project_for_import(ctx: RequestContext, project_id: uuid.UUID) -> Project:
    """The project an import goes into: it exists, and the caller may write to it."""
    project = (
        await ctx.db.execute(
            select(Project).where(
                Project.id == project_id,
                Project.household_id == ctx.household_id,
                Project.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    ctx.require_project_write(project.id)
    return project


@router.post("/transactions/import/preview", response_model=ImportPreviewResponse)
async def preview_import(
    project_id: uuid.UUID = Form(...),
    source_account_id: uuid.UUID = Form(...),
    currency: str = Form(...),
    file_format: str = Form(default="auto", alias="format", pattern="^(auto|csv|ofx|qif|pdf)$"),
    date_column: str | None = Form(default=None),
    amount_column: str | None = Form(default=None),
    debit_column: str | None = Form(default=None),
    credit_column: str | None = Form(default=None),
    payee_column: str | None = Form(default=None),
    notes_column: str | None = Form(default=None),
    reference_column: str | None = Form(default=None),
    date_format: str = Form(default="%Y-%m-%d"),
    skip_rows: int = Form(default=0, ge=0, le=200),
    qif_date_order: str = Form(default="dmy", pattern="^(dmy|mdy|ymd)$"),
    # a locked PDF statement's password: opens this one file and is not kept
    password: str | None = Form(default=None, max_length=200),
    # keep the typed password on the card (account managers only; only once it opened the file)
    save_password: bool = Form(default=False),
    # a statement layout to check this PDF's totals with, instead of the card's own
    layout_id: uuid.UUID | None = Form(default=None),
    file: UploadFile = File(...),
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ImportPreviewResponse:
    rate_limit.hit("import", ctx.user.id)
    await _project_for_import(ctx, project_id)
    content = await file.read()
    kind = detect_format(file.filename, content) if file_format == "auto" else file_format
    source = (
        await ctx.db.execute(
            select(Account).where(
                Account.id == source_account_id, Account.household_id == ctx.household_id
            )
        )
    ).scalar_one_or_none()
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="invalid source account"
        )
    hidden = await hidden_account_ids(ctx)
    await assert_visible_accounts(ctx, [source.id])
    unread_lines: list[str] = []
    statement: import_pdf.PdfStatement | None = None
    try:
        if kind == "pdf":
            if not statement_password.is_card(source):
                raise ImportError_(
                    "PDF statements are read only for credit card accounts; for a bank account, "
                    "download the statement as CSV, OFX or QIF"
                )
            if save_password and not ctx.has_permission("account.manage"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="only people who manage accounts can save a statement password",
                )
            typed = password or None
            saved = None if typed else await statement_password.opened(ctx, source)
            statement = await _read_pdf(content, typed or saved, saved_used=saved is not None)
            parsed_rows, unread_lines = statement.rows, statement.unread
            if typed and save_password:
                await statement_password.save(ctx, source, typed)
        elif kind == "ofx":
            parsed_rows = parse_ofx(content)
        elif kind == "qif":
            parsed_rows = parse_qif(content, date_order=qif_date_order)
        else:
            if not date_column or not payee_column:
                raise ImportError_("choose the date and description columns")
            parsed_rows = parse_csv(
                content,
                date_column=date_column,
                payee_column=payee_column,
                amount_column=amount_column or None,
                debit_column=debit_column or None,
                credit_column=credit_column or None,
                notes_column=notes_column or None,
                reference_column=reference_column or None,
                date_format=date_format,
                skip_rows=skip_rows,
            )
    except ImportError_ as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if len(parsed_rows) > rate_limit.MAX_IMPORT_ROWS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"a statement can have at most {rate_limit.MAX_IMPORT_ROWS} rows; split the file and import it in parts",
        )

    duplicates = await _mark_duplicates(ctx, source, parsed_rows)
    # a rule pointing at a heading, or at an account they may not know of, must not be suggested
    advance_accounts = set(
        (
            await ctx.db.execute(
                select(Account.id).where(
                    Account.household_id == ctx.household_id,
                    Account.system_key.in_((ADVANCE_RECEIVED, ADVANCE_PAID)),
                )
            )
        ).scalars().all()
    )
    unusable = hidden | advance_accounts | await heading_ids(ctx.db, household_id=ctx.household_id)
    preview_rows = []
    rules = await _active_rules(ctx)
    for row, is_duplicate in zip(parsed_rows, duplicates, strict=True):
        category_account_id = _suggested_category(row.payee_name, rules)
        if category_account_id is not None and uuid.UUID(str(category_account_id)) in unusable:
            category_account_id = None
        preview_rows.append(
            ImportPreviewRow(
                row_number=row.row_number,
                date=row.date,
                amount=row.amount,
                payee_name=row.payee_name,
                notes=row.notes,
                account_id=uuid.UUID(category_account_id) if category_account_id else None,
                reference_no=row.external_id[:100] if row.external_id else None,
                duplicate=is_duplicate,
            )
        )

    totals, suggested, other_lines = None, [], []
    if statement is not None:
        other_lines = [layout_api.other_line(line) for line in statement.other]
        totals, suggested = await layout_api.preview_totals(
            ctx, layout_id or source.statement_layout_id, layout_id is None, statement.other,
            [r.amount for r in parsed_rows],
        )

    return ImportPreviewResponse(
        project_id=project_id,
        source_account_id=source_account_id,
        currency=currency.upper(),
        format=kind,
        rows=preview_rows,
        unread_lines=unread_lines,
        other_lines=other_lines,
        totals=totals,
        suggested_layouts=suggested,
    )


@router.post("/transactions/import/confirm", response_model=ImportConfirmResponse)
async def confirm_import(
    payload: ImportConfirmRequest,
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> ImportConfirmResponse:
    project = await _project_for_import(ctx, payload.project_id)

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
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="source_account_id must be an asset or liability account",
        )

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
    await assert_not_exchange(
        ctx.db, household_id=ctx.household_id, account_ids=accounts_by_id.keys()
    )
    await assert_not_advance(
        ctx.db, household_id=ctx.household_id, account_ids=accounts_by_id.keys()
    )
    headings = await heading_ids(ctx.db, household_id=ctx.household_id)
    if source_account.id in headings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=heading_detail(source_account)
        )
    on_heading = [
        (i, accounts_by_id[r.account_id])
        for i, r in enumerate(payload.rows, start=1)
        if r.account_id in headings
    ]
    if on_heading:
        listing = ", ".join(f"row {i} ({a.name})" for i, a in on_heading)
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
            (i, r.date)
            for i, (r, rate) in enumerate(zip(payload.rows, rates, strict=True), start=1)
            if rate is None
        ]
        if missing_rows:
            listing = ", ".join(f"row {i} ({d.isoformat()})" for i, d in missing_rows)
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"no exchange rate for {currency} to {project.base_currency}: {listing}",
            )

    created: list[Transaction] = []
    for row, project_rate in zip(payload.rows, rates, strict=True):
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
        category_direction = (
            EntryDirection.credit
            if source_direction is EntryDirection.debit
            else EntryDirection.debit
        )

        # Ensure a payee row exists so future rule-matching/renaming has a stable id to work with.
        payee_result = await ctx.db.execute(
            select(Payee).where(
                Payee.household_id == ctx.household_id, Payee.name == row.payee_name
            )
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
            reference_no=row.reference_no,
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
                split_mode=SplitMode.none,
                primary_amount=split_source.primary_amount,
                sort_order=0,
            )
        )
        txn.lines.append(
            TransactionLine(
                account_id=category_account.id,
                direction=category_direction,
                split_mode=SplitMode.none,
                primary_amount=split_category.primary_amount,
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
