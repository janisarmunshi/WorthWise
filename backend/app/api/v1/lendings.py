"""Money you lent: who has it, what is still owed, what is overdue, and the entries behind it."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select

from app.api.deps import RequestContext, require_any_permission, require_permission
from app.api.v1.holdings import _account
from app.core.config import settings
from app.models.account import Account
from app.models.debtor import Debtor
from app.models.enums import AccountType, NormalBalance, TransactionStatus
from app.models.lending import (
    LEND,
    REPAY,
    WRITE_OFF,
    Lending,
    LendingDocument,
    LendingEntry,
    LendingReminder,
)
from app.models.notification import Notification
from app.models.project import Project
from app.schemas.lending import (
    LendingDetail,
    LendingDocumentRead,
    LendingEntryIn,
    LendingEntryRead,
    LendingIn,
    LendingRead,
    LendingUpdate,
    PreparedIn,
    PreparedOut,
    ReminderRead,
)
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services import attachments as att
from app.services import debt_reminders
from app.services.account_codes import next_child_code
from app.services.currencies import assert_known_currency
from app.services.debt_accounts import next_on, sent_and_history, set_contacts
from app.services.debt_reminders import KIND as DEBT_KIND
from app.services.debt_schedule import Debt
from app.services.debt_wording import load_settings
from app.services.lending_reminders import KIND as LENDING_KIND
from app.services.lending_reminders import (
    MANUAL_FOOTER,
    is_stopped,
    lender_for,
    owed_for,
    render,
    stopped_on,
    totals,
)
from app.services.portfolio import money

router = APIRouter(tags=["lendings"])
VIEW = require_any_permission("transaction.create", "report.view")
RECEIVABLES = "1300"
INTEREST_ACCOUNT = "Interest on money lent"
WRITE_OFF_ACCOUNT = "Money lent not repaid"
ZERO = Decimal(0)
MAX_DOCUMENTS = 20
MAX_HISTORY = 50


def _today() -> date:
    return date.today()


def _422(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def _visible(ctx: RequestContext, ln: Lending) -> bool:
    return ctx.sees_item_in(ln.project_id)


async def _get(ctx: RequestContext, lending_id: uuid.UUID) -> Lending:
    ln = (await ctx.db.execute(select(Lending).where(Lending.id == lending_id, Lending.household_id == ctx.household_id))).scalar_one_or_none()
    if ln is None or not _visible(ctx, ln):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="loan not found")
    return ln


async def _entries(ctx: RequestContext, ln: Lending) -> list[LendingEntry]:
    return list((await ctx.db.execute(
        select(LendingEntry).where(LendingEntry.lending_id == ln.id).order_by(LendingEntry.on, LendingEntry.created_at)
    )).scalars())


_totals = totals


async def _setups(ctx: RequestContext, loans: list[Lending]) -> dict[uuid.UUID, Debtor]:
    """Each loan's reminder setup (its contacts, stops and switch), by loan id; a loan without one
    is left out."""
    if not loans:
        return {}
    by_account = {ln.account_id: ln.id for ln in loans}
    rows = (await ctx.db.execute(
        select(Debtor).where(Debtor.account_id.in_(list(by_account)))
    )).scalars()
    return {by_account[d.account_id]: d for d in rows}


async def _setup(ctx: RequestContext, ln: Lending) -> Debtor | None:
    return (await _setups(ctx, [ln])).get(ln.id)


def _mode(ln: Lending, d: Debtor | None) -> str:
    """'auto' while the setup is switched on; otherwise what the loan keeps ('off' or 'manual')."""
    return "auto" if d is not None and d.enabled else ln.reminder_mode


async def _next_dates(ctx: RequestContext, loans: list[Lending], today: date,
                      setups: dict[uuid.UUID, Debtor]) -> dict[uuid.UUID, date | None]:
    """The day the next automatic reminder would go for each loan, on the reminder schedule
    (debt_accounts.next_on); None while automatic reminders cannot run. The send's UTC day stands
    in for the sender's local day, like the server date `today` does."""
    out: dict[uuid.UUID, date | None] = {ln.id: None for ln in loans}
    live = []
    for ln in loans:
        d = setups.get(ln.id)
        if (d is not None and d.enabled and not is_stopped(d) and ln.due_on is not None
                and (d.email or debt_reminders.whatsapp_ok(d))):
            live.append((ln, d))
    if not live:
        return out
    owed = await owed_for(ctx.db, [ln.id for ln, _ in live])
    levels, heads_up, _ = await load_settings(ctx.db, ctx.household_id)
    for ln, d in live:
        if owed[ln.id] <= 0:
            continue
        sent, _ = await sent_and_history(ctx.db, d.id, ln.id)
        debt = Debt(owed=owed[ln.id], due_on=ln.due_on, currency=ln.currency)
        out[ln.id] = next_on(debt, today, levels, heads_up, d, sent)
    return out


def _read(ln: Lending, d: Debtor | None, entries: list[LendingEntry], today: date,
          next_reminder_on: date | None = None) -> LendingRead:
    lent, repaid, written, interest = _totals(entries)
    owed = money(lent - repaid - written)
    return LendingRead(
        id=ln.id, person=ln.person, project_id=ln.project_id, account_id=ln.account_id, currency=ln.currency,
        lent_on=ln.lent_on, due_on=ln.due_on, interest_rate=ln.interest_rate, notes=ln.notes,
        lent=money(lent), repaid=money(repaid), written_off=money(written), interest_received=money(interest),
        outstanding=owed, closed=owed <= 0, overdue=owed > 0 and ln.due_on is not None and ln.due_on < today,
        last_activity=max((e.on for e in entries), default=ln.lent_on),
        contact_phone=d.phone if d else None, contact_email=d.email if d else None,
        reminder_mode=_mode(ln, d),
        stopped=is_stopped(d),
        stopped_on=stopped_on(d),
        whatsapp_agreed=d is not None and d.whatsapp_consent_at is not None,
        whatsapp_available=bool(settings.whatsapp_enabled),
        next_reminder_on=next_reminder_on if owed > 0 else None,
    )


def _stage(n: Notification) -> str:
    """The old loan wording of a stage: a reminder-setup row's level 0 is the heads-up ('before', or
    'due' on the due day), any later level is 'overdue'."""
    if n.kind != DEBT_KIND:
        return n.stage or "due"
    if n.stage == "0":
        return "before" if n.for_date is not None and n.send_at.date() < n.for_date else "due"
    return "overdue"


async def _documents(ctx: RequestContext, ln: Lending) -> list[LendingDocument]:
    return list((await ctx.db.execute(select(LendingDocument).where(LendingDocument.lending_id == ln.id).order_by(LendingDocument.created_at))).scalars())


async def _reminders(ctx: RequestContext, ln: Lending, d: Debtor | None = None) -> list[ReminderRead]:
    """The loan's reminder history: the owner's own prepared ones, and the automatic ones the queue holds
    under either kind (the old loan sender's, and the reminder setup's); cancelled ones never went
    anywhere, so they are left out; newest first."""
    manual = (await ctx.db.execute(
        select(LendingReminder).where(LendingReminder.lending_id == ln.id, LendingReminder.how == "manual")
        .order_by(LendingReminder.created_at.desc(), LendingReminder.id).limit(MAX_HISTORY)
    )).scalars()
    subjects = (Notification.kind == LENDING_KIND) & (Notification.subject_id == ln.id)
    if d is not None:
        subjects = subjects | ((Notification.kind == DEBT_KIND) & (Notification.subject_id == d.id))
    auto = (await ctx.db.execute(
        select(Notification).where(subjects, Notification.status != "cancelled")
        .order_by(Notification.send_at.desc(), Notification.id).limit(MAX_HISTORY)
    )).scalars()
    out = [ReminderRead(id=r.id, channel=r.channel, how=r.how, stage=r.stage, overdue_number=r.overdue_number,
                        status=r.status, created_at=r.created_at) for r in manual]
    out += [ReminderRead(id=n.id, channel=n.channel, how="auto", stage=_stage(n), overdue_number=n.stage_number,
                         status=n.status, created_at=n.send_at) for n in auto]
    out.sort(key=lambda r: r.created_at, reverse=True)
    return out[:MAX_HISTORY]


async def _detail(ctx: RequestContext, ln: Lending) -> LendingDetail:
    entries = await _entries(ctx, ln)
    today = _today()
    setups = await _setups(ctx, [ln])
    next_date = (await _next_dates(ctx, [ln], today, setups))[ln.id]
    return LendingDetail(
        **_read(ln, setups.get(ln.id), entries, today, next_date).model_dump(),
        entries=[LendingEntryRead(id=e.id, on=e.on, kind=e.kind, principal=e.principal, interest=e.interest, note=e.note, transaction_id=e.transaction_id) for e in reversed(entries)],
        documents=[LendingDocumentRead(id=d.id, name=d.name, content_type=d.content_type, size=d.size, created_at=d.created_at) for d in await _documents(ctx, ln)],
        reminders=await _reminders(ctx, ln, setups.get(ln.id)),
    )


async def _receivable(ctx: RequestContext, person: str, currency: str) -> Account:
    """A receivable of its own for each loan, so two loans to the same person never mix."""
    accounts = list((await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id))).scalars())
    parent = next((a for a in accounts if a.code == RECEIVABLES), None)
    if parent is None:
        raise _422(f"the chart has no account {RECEIVABLES}; add it, or restore the standard chart")
    names = {a.name for a in accounts if a.parent_account_id == parent.id}
    name, n = f"Loan to {person}"[:200], 2
    while name in names:
        name, n = f"Loan to {person} ({n})"[:200], n + 1
    account = Account(household_id=ctx.household_id, code=next_child_code(parent.code, {a.code for a in accounts}), name=name,
                      type=parent.type, normal_balance=parent.normal_balance, parent_account_id=parent.id, currency=currency)
    ctx.db.add(account)
    await ctx.db.flush()
    return account


async def _post(ctx: RequestContext, ln: Lending, payload: LendingEntryIn) -> uuid.UUID:
    from app.api.v1.transactions import create_transaction

    D, C = "debit", "credit"
    pay = payload.pay_account_id
    if payload.kind == LEND:
        lines = [TransactionLineInput(account_id=ln.account_id, direction=D, amount=payload.principal),
                 TransactionLineInput(account_id=pay, direction=C, amount=payload.principal)]
        description = f"Lent to {ln.person}"
    elif payload.kind == REPAY:
        lines = [TransactionLineInput(account_id=pay, direction=D, amount=payload.principal + payload.interest)]
        if payload.principal > 0:
            lines.append(TransactionLineInput(account_id=ln.account_id, direction=C, amount=payload.principal))
        if payload.interest > 0:
            income = await _account(ctx, INTEREST_ACCOUNT, "4300", AccountType.income, NormalBalance.credit, currency=None)
            lines.append(TransactionLineInput(account_id=income.id, direction=C, amount=payload.interest))
        description = f"Repaid by {ln.person}"
    else:
        loss = await _account(ctx, WRITE_OFF_ACCOUNT, "5900", AccountType.expense, NormalBalance.debit, currency=None)
        lines = [TransactionLineInput(account_id=loss.id, direction=D, amount=payload.principal),
                 TransactionLineInput(account_id=ln.account_id, direction=C, amount=payload.principal)]
        description = f"Written off: loan to {ln.person}"
    made = await create_transaction(
        TransactionCreate(project_id=ln.project_id, date=payload.on, currency=ln.currency, status=TransactionStatus.posted,
                          description=description, notes=payload.note, lines=lines),
        ctx,
    )
    return made.id


def _check_mode(ln: Lending, d: Debtor | None) -> None:
    if d is not None and d.enabled and (ln.due_on is None or not d.email):
        raise _422("automatic reminders need a due date and the borrower's email")


def _new_setup(ctx: RequestContext, ln: Lending) -> Debtor:
    return Debtor(household_id=ctx.household_id, account_id=ln.account_id, name=ln.person,
                  email=None, phone=None, whatsapp_consent_at=None, stops={}, link_version=0,
                  enabled=False, term_days=0, ended_noted=False)


def _set_mode(ctx: RequestContext, ln: Lending, d: Debtor, mode: str) -> None:
    """'auto' switches the setup on (and the loan keeps 'manual' for when it is switched off again);
    'off' or 'manual' switches it off and is kept on the loan."""
    if mode == "auto":
        if not d.enabled:
            d.set_up_by = ctx.user.id
        d.enabled = True
        ln.reminder_mode = "manual"
    else:
        d.enabled = False
        ln.reminder_mode = mode


def _check_entry(payload: LendingEntryIn, owed: Decimal) -> None:
    if payload.kind in (LEND, REPAY) and payload.pay_account_id is None:
        raise _422("choose the account the money leaves or arrives in")
    if payload.kind != REPAY and payload.interest:
        raise _422("interest comes with a repayment")
    if payload.principal + payload.interest <= 0:
        raise _422("enter an amount")
    if payload.kind in (REPAY, WRITE_OFF) and payload.principal > owed:
        raise _422(f"only {owed} is still owed")


@router.post("/lendings", response_model=LendingDetail, status_code=status.HTTP_201_CREATED)
async def create_lending(payload: LendingIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> LendingDetail:
    project = (await ctx.db.execute(select(Project).where(Project.id == payload.project_id, Project.household_id == ctx.household_id, Project.deleted_at.is_(None)))).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    ctx.require_project_write(project.id)
    if not ctx.sees_full_amounts(project.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="money lent needs access to the full amounts of the project")
    if payload.due_on is not None and payload.due_on < payload.lent_on:
        raise _422("the due date is before the day it was lent")
    currency = await assert_known_currency(ctx.db, payload.currency)
    first = LendingEntryIn(kind=LEND, on=payload.lent_on, principal=payload.amount, pay_account_id=payload.pay_account_id, note=payload.notes)
    _check_entry(first, ZERO)
    account = await _receivable(ctx, payload.person.strip(), currency)
    ln = Lending(household_id=ctx.household_id, project_id=project.id, account_id=account.id, person=payload.person.strip(), currency=currency,
                 lent_on=payload.lent_on, due_on=payload.due_on, interest_rate=payload.interest_rate, notes=payload.notes, created_by=ctx.user.id,
                 reminder_mode=payload.reminder_mode)
    d = None
    if payload.contact_email or payload.contact_phone or payload.reminder_mode == "auto":
        # the loan's contacts and switch live on its account's reminder setup
        d = _new_setup(ctx, ln)
        d.email, d.phone = payload.contact_email, payload.contact_phone
    if d is not None:
        _set_mode(ctx, ln, d, payload.reminder_mode)
    _check_mode(ln, d)
    ctx.db.add(ln)
    if d is not None:
        ctx.db.add(d)
    await ctx.db.flush()
    txn = await _post(ctx, ln, first)
    ctx.db.add(LendingEntry(household_id=ctx.household_id, lending_id=ln.id, on=first.on, kind=LEND, principal=first.principal, interest=ZERO, note=first.note, transaction_id=txn))
    await ctx.db.flush()
    return await _detail(ctx, ln)


@router.get("/lendings", response_model=list[LendingRead])
async def list_lendings(ctx: RequestContext = Depends(VIEW)) -> list[LendingRead]:
    """Open loans first (overdue at the top), then the ones repaid."""
    today = _today()
    out = []
    loans = [ln for ln in (await ctx.db.execute(select(Lending).where(Lending.household_id == ctx.household_id))).scalars() if _visible(ctx, ln)]
    setups = await _setups(ctx, loans)
    next_dates = await _next_dates(ctx, loans, today, setups)
    for ln in loans:
        out.append(_read(ln, setups.get(ln.id), await _entries(ctx, ln), today, next_dates[ln.id]))
    out.sort(key=lambda r: (r.closed, not r.overdue, r.due_on or date.max, r.person.lower()))
    return out


@router.get("/lendings/{lending_id}", response_model=LendingDetail)
async def get_lending(lending_id: uuid.UUID, ctx: RequestContext = Depends(VIEW)) -> LendingDetail:
    return await _detail(ctx, await _get(ctx, lending_id))


@router.patch("/lendings/{lending_id}", response_model=LendingDetail)
async def update_lending(lending_id: uuid.UUID, payload: LendingUpdate, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> LendingDetail:
    """Change the due date, the agreed interest or the notes; amounts change only through entries."""
    ln = await _get(ctx, lending_id)
    ctx.require_project_write(ln.project_id)
    changes = payload.model_dump(exclude_unset=True)
    d = await _setup(ctx, ln)
    contact = {k: changes.pop(k) for k in ("contact_email", "contact_phone", "reminder_mode")
               if k in changes}
    wanted = (contact.get("contact_email") or contact.get("contact_phone")
              or contact.get("reminder_mode") == "auto")
    if d is None and wanted:
        d = _new_setup(ctx, ln)
        ctx.db.add(d)
    if d is not None:
        set_contacts(d, contact.get("contact_email", d.email),
                     contact.get("contact_phone", d.phone))
    if "reminder_mode" in contact:
        if d is not None:
            _set_mode(ctx, ln, d, contact["reminder_mode"])
        else:
            ln.reminder_mode = contact["reminder_mode"]
    for field, value in changes.items():
        setattr(ln, field, value)
    _check_mode(ln, d)
    if ln.due_on is not None and ln.due_on < ln.lent_on:
        raise _422("the due date is before the day it was lent")
    await ctx.db.flush()
    return await _detail(ctx, ln)


@router.post("/lendings/{lending_id}/entries", response_model=LendingDetail, status_code=status.HTTP_201_CREATED)
async def add_entry(lending_id: uuid.UUID, payload: LendingEntryIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> LendingDetail:
    """Lend more, record a repayment (with any interest), or write off what will not come back."""
    ln = await _get(ctx, lending_id)
    ctx.require_project_write(ln.project_id)
    if not ctx.sees_full_amounts(ln.project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="money lent needs access to the full amounts of the project")
    entries = await _entries(ctx, ln)
    if payload.on < ln.lent_on:
        raise _422("this is dated before the loan was made")
    lent, repaid, written, _ = _totals(entries)
    _check_entry(payload, money(lent - repaid - written))
    txn = await _post(ctx, ln, payload)
    ctx.db.add(LendingEntry(household_id=ctx.household_id, lending_id=ln.id, on=payload.on, kind=payload.kind, principal=payload.principal,
                            interest=payload.interest, note=payload.note, transaction_id=txn))
    await ctx.db.flush()
    return await _detail(ctx, ln)


# --- proof documents kept with a loan ------------------------------------------------------------


@router.post("/lendings/{lending_id}/documents", response_model=LendingDetail, status_code=status.HTTP_201_CREATED)
async def add_document(lending_id: uuid.UUID, file: UploadFile, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> LendingDetail:
    ln = await _get(ctx, lending_id)
    ctx.require_project_write(ln.project_id)
    if len(await _documents(ctx, ln)) >= MAX_DOCUMENTS:
        raise _422(f"a loan keeps up to {MAX_DOCUMENTS} documents; remove one first")
    key, ctype, size = await att.store_upload(ctx.household_id, file)
    ctx.db.add(LendingDocument(household_id=ctx.household_id, lending_id=ln.id, storage_key=key, name=att.sanitize_filename(file.filename),
                               content_type=ctype, size=size, created_by=ctx.user.id))
    await ctx.db.flush()
    return await _detail(ctx, ln)


async def _document(ctx: RequestContext, lending_id: uuid.UUID, doc_id: uuid.UUID) -> tuple[Lending, LendingDocument]:
    ln = await _get(ctx, lending_id)
    d = (await ctx.db.execute(select(LendingDocument).where(LendingDocument.id == doc_id, LendingDocument.lending_id == ln.id))).scalar_one_or_none()
    if d is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="document not found")
    return ln, d


@router.get("/lendings/{lending_id}/documents/{doc_id}")
async def get_document(lending_id: uuid.UUID, doc_id: uuid.UUID, ctx: RequestContext = Depends(VIEW)) -> FileResponse:
    _, d = await _document(ctx, lending_id, doc_id)
    return att.serve(d.storage_key, ctx.household_id, d.name, missing="document file missing")


@router.delete("/lendings/{lending_id}/documents/{doc_id}", response_model=LendingDetail)
async def delete_document(lending_id: uuid.UUID, doc_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> LendingDetail:
    ln, d = await _document(ctx, lending_id, doc_id)
    ctx.require_project_write(ln.project_id)
    path = att.resolve(d.storage_key, ctx.household_id)
    await ctx.db.delete(d)
    await ctx.db.flush()
    if path is not None:
        path.unlink(missing_ok=True)
    return await _detail(ctx, ln)


# --- reminders the owner sends by hand -----------------------------------------------------------


@router.post("/lendings/{lending_id}/reminders/prepared", response_model=PreparedOut)
async def prepare_reminder(lending_id: uuid.UUID, payload: PreparedIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> PreparedOut:
    """The wording for a reminder the owner sends from their own phone or mail. It is noted once per channel per day (UTC)."""
    ln = await _get(ctx, lending_id)
    ctx.require_project_write(ln.project_id)
    today = _today()
    lent, repaid, written, _ = _totals(await _entries(ctx, ln))
    owed = money(lent - repaid - written)
    if owed <= 0:
        raise _422("this loan is settled")
    d = await _setup(ctx, ln)
    if payload.channel == "whatsapp" and not (d and d.phone):
        raise _422("add the borrower's mobile first")
    if payload.channel == "email" and not (d and d.email):
        raise _422("add the borrower's email first")
    lender = await lender_for(ctx.db, ln)
    msg = render(ln.person, owed, ln.currency, ln.due_on, today, lender.name, ln.interest_rate, footer=MANUAL_FOOTER)
    # one clock on both sides: the database's current UTC date against the row's UTC date
    already = (await ctx.db.execute(select(LendingReminder.id).where(
        LendingReminder.lending_id == ln.id, LendingReminder.how == "manual", LendingReminder.channel == payload.channel,
        func.date(func.timezone("UTC", LendingReminder.created_at)) == func.date(func.timezone("UTC", func.now())),
    ).limit(1))).first() is not None
    if not already:
        ctx.db.add(LendingReminder(
            household_id=ctx.household_id, lending_id=ln.id, channel=payload.channel, how="manual", status="prepared",
            stage="due" if ln.due_on is None or today <= ln.due_on else "overdue", overdue_number=None, for_due_on=ln.due_on or ln.lent_on,
        ))
        await ctx.db.flush()
    return PreparedOut(subject=msg.subject, text=msg.text)
