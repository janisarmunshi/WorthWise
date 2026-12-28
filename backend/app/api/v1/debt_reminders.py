"""Reminder levels and the owner's own wording for money owed to the account holder."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import (
    RequestContext,
    require_any_permission,
    require_household,
    require_permission,
)
from app.models.account import Account, AccountProjectVisibility
from app.models.debtor import Debtor, DebtReminderSettings
from app.models.lending import Lending
from app.models.project import Project
from app.schemas.debt_reminders import (
    DebtorIn,
    DebtorRead,
    HistoryItem,
    PreviewIn,
    PreviewOut,
    SettingsIn,
    SettingsOut,
)
from app.services import debt_accounts
from app.services import debt_wording as wording
from app.services.account_visibility import hidden_account_ids
from app.services.lending_reminders import clean_name

router = APIRouter(prefix="/debt-reminders", tags=["debt-reminders"])

MANAGE = "account.manage"
PEOPLE = require_any_permission(MANAGE, "transaction.create")


@router.get("/settings", response_model=SettingsOut)
async def get_settings(ctx: RequestContext = Depends(PEOPLE)) -> SettingsOut:
    row = (
        await ctx.db.execute(
            select(DebtReminderSettings).where(DebtReminderSettings.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    return SettingsOut(
        heads_up=row.heads_up if row else True,
        saved=row is not None,
        levels=wording.effective_levels(row.levels if row else None),
    )


@router.put("/settings", response_model=SettingsOut)
async def put_settings(body: SettingsIn, ctx: RequestContext = Depends(require_permission(MANAGE))) -> SettingsOut:
    levels = []
    for i, lv in enumerate(body.levels):
        levels.append({
            "start_days": lv.start_days,
            "every_days": None if i == 0 else lv.every_days,
            "max_count": lv.max_count,
            "subject": (lv.subject or "").strip() or None,
            "body": (lv.body or "").strip() or None,
        })
    row = (
        await ctx.db.execute(
            select(DebtReminderSettings).where(DebtReminderSettings.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    if row is None:
        row = DebtReminderSettings(household_id=ctx.household_id, levels=levels, heads_up=body.heads_up)
        ctx.db.add(row)
    else:
        row.levels = levels
        row.heads_up = body.heads_up
    await ctx.db.flush()
    return SettingsOut(heads_up=row.heads_up, saved=True, levels=wording.effective_levels(row.levels))


@router.post("/preview", response_model=PreviewOut)
async def preview(body: PreviewIn, ctx: RequestContext = Depends(PEOPLE)) -> PreviewOut:
    your_name = clean_name(ctx.user.display_name, "You")
    d_subject, d_body = wording.DEFAULT_WORDING[body.level]
    values = wording.Values(
        name="Kofi", amount_owed="GHS 1,200.00", oldest_date="1 Nov 2026", days_late="27",
        due_date="6 Nov 2026", interest_rate="", your_name=your_name,
    )
    subject, text = wording.render(
        (body.subject or "").strip() or d_subject, (body.body or "").strip() or d_body, values
    )
    subject, text = wording.email_text(
        subject, text, f"Automated message from countpanda.com, sent for {your_name}",
        "https://countpanda.com/borrower/…",
    )
    return PreviewOut(subject=subject, body=text, your_name=your_name)


# --- the setup on one receivable account -----------------------------------------------------

accounts_router = APIRouter(prefix="/accounts", tags=["debt-reminders"])


def _today() -> date:
    return date.today()


def _404() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such receivable account")


def _403(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


async def _receivable(ctx: RequestContext, account_id: uuid.UUID) -> tuple[Account, Lending | None]:
    """The account and its loan (if any); 404 when it is not a receivable the caller sees."""
    account = (
        await ctx.db.execute(
            select(Account).where(
                Account.id == account_id, Account.household_id == ctx.household_id
            )
        )
    ).scalar_one_or_none()
    if account is None or not await debt_accounts.is_receivable(ctx.db, account):
        raise _404()
    loan = await debt_accounts.loan_for(ctx.db, account.id)
    if loan is not None:
        if not ctx.sees_item_in(loan.project_id):
            raise _404()
    elif account.id in await hidden_account_ids(ctx):
        raise _404()
    return account, loan


async def _may_manage(ctx: RequestContext, account: Account) -> None:
    """account.manage and full amounts in every project the account can be used in."""
    if not ctx.has_permission(MANAGE):
        raise _403(f"missing permission: {MANAGE}")
    projects = set(
        (
            await ctx.db.execute(
                select(AccountProjectVisibility.project_id).where(
                    AccountProjectVisibility.account_id == account.id
                )
            )
        ).scalars()
    )
    if not projects:  # no allow-list: every project
        projects = set(
            (
                await ctx.db.execute(
                    select(Project.id).where(Project.household_id == ctx.household_id)
                )
            ).scalars()
        )
    for project_id in projects:
        if not (ctx.can_access_project(project_id) and ctx.sees_full_amounts(project_id)):
            raise _403("reminders on this account need full amounts in every project it is used in")


def _may_change_loan(ctx: RequestContext, loan: Lending) -> None:
    if not ctx.has_permission("transaction.create"):
        raise _403("missing permission: transaction.create")
    ctx.require_project_write(loan.project_id)


async def _debtor(
    ctx: RequestContext, account: Account, loan: Lending | None
) -> tuple[Debtor, bool]:
    """The saved setup, or an unsaved one with the defaults (and False)."""
    row = (
        await ctx.db.execute(select(Debtor).where(Debtor.account_id == account.id))
    ).scalar_one_or_none()
    if row is not None:
        return row, True
    return Debtor(
        household_id=ctx.household_id,
        account_id=account.id,
        name=loan.person if loan else account.name,
        email=None,
        phone=None,
        whatsapp_consent_at=None,
        stops={},
        link_version=0,
        enabled=False,
        term_days=0,
        owed_since=None,
        hold_level=None,
        raised_level=None,
        paused_until=None,
        ended_for=None,
        ended_noted=False,
        set_up_by=None,
    ), False


def _stopped(d: Debtor) -> bool:
    stops = d.stops or {}
    return (d.email is not None and d.email in stops) or (d.phone is not None and d.phone in stops)


async def _read(
    ctx: RequestContext, account: Account, loan: Lending | None, d: Debtor, saved: bool
) -> DebtorRead:
    today = _today()
    levels, heads_up, _ = await wording.load_settings(ctx.db, ctx.household_id)
    debt = await debt_accounts.account_debt(ctx.db, ctx.household_id, account, d, today)
    sent, history = await debt_accounts.sent_and_history(
        ctx.db, d.id if saved else None, loan.id if loan else None
    )
    stopped = _stopped(d)
    return DebtorRead(
        account_id=account.id,
        is_loan=loan is not None,
        name=d.name,
        email=d.email,
        phone=d.phone,
        whatsapp_agreed=d.whatsapp_consent_at is not None,
        enabled=d.enabled,
        term_days=d.term_days,
        owed_since=d.owed_since,
        hold=d.hold_level is not None,
        raised_level=d.raised_level,
        paused_until=d.paused_until,
        level=debt_accounts.current_level(debt, today, levels, d.hold_level, d.raised_level),
        why=debt_accounts.why(debt, today),
        next_on=(
            debt_accounts.next_on(debt, today, levels, heads_up, d, sent)
            if debt is not None and d.enabled and not stopped
            else None
        ),
        ended=debt is not None and debt.due_on is not None and d.ended_for == debt.due_on,
        stopped=stopped,
        owed=debt.owed if debt is not None else None,
        currency=debt.currency if debt is not None else None,
        history=[
            HistoryItem(at=h.at, level=h.level, label=h.label, channel=h.channel, status=h.status)
            for h in history
        ],
    )


@accounts_router.get("/{account_id}/reminders", response_model=DebtorRead)
async def get_setup(
    account_id: uuid.UUID, ctx: RequestContext = Depends(require_household)
) -> DebtorRead:
    account, loan = await _receivable(ctx, account_id)
    if loan is None:
        await _may_manage(ctx, account)
    d, saved = await _debtor(ctx, account, loan)
    return await _read(ctx, account, loan, d, saved)


@accounts_router.put("/{account_id}/reminders", response_model=DebtorRead)
async def put_setup(
    account_id: uuid.UUID, body: DebtorIn, ctx: RequestContext = Depends(require_household)
) -> DebtorRead:
    account, loan = await _receivable(ctx, account_id)
    if loan is None:
        await _may_manage(ctx, account)
    else:
        _may_change_loan(ctx, loan)
    d, saved = await _debtor(ctx, account, loan)
    if (body.email or None) != (d.email or None):
        # a new address retires every stop link issued so far (a stop stays tied to its address)
        d.link_version = (d.link_version or 0) + 1
    if (body.phone or None) != (d.phone or None):
        # a new number needs the person's WhatsApp agreement again
        d.whatsapp_consent_at = None
    if body.enabled and not d.enabled:
        d.set_up_by = ctx.user.id
    d.name, d.email, d.phone, d.enabled = body.name, body.email, body.phone, body.enabled
    d.term_days, d.owed_since = body.term_days, body.owed_since
    d.raised_level, d.paused_until = body.raised_level, body.paused_until
    if not body.hold:
        d.hold_level = None
    elif d.hold_level is None:
        # held at the climbed level it is at now (0 while nothing is late); a raise stays on top
        levels, _, _ = await wording.load_settings(ctx.db, ctx.household_id)
        debt = await debt_accounts.account_debt(ctx.db, ctx.household_id, account, d, _today())
        d.hold_level = debt_accounts.current_level(debt, _today(), levels, None, None) or 0
    if d.enabled and loan is None:
        today = _today()
        if await debt_accounts.account_debt(ctx.db, ctx.household_id, account, d, today) is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="reminders need an account kept in one currency",
            )
    if not saved:
        ctx.db.add(d)
    await ctx.db.flush()
    return await _read(ctx, account, loan, d, True)
