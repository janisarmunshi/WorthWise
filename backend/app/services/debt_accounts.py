"""What a receivable account is owed, and what reminders went for it.

A loan's account takes its amount and due date from the loan. Any other receivable takes them from
the ledger: increases on the account are charges, decreases are payments (posted, not deleted, dated
today or earlier), and its opening balance is a charge dated ``owed_since`` (default: the day the
account was created). Hidden parts count in full, whoever asks, and are never itemised.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.account import Account
from app.models.debtor import Debtor
from app.models.enums import EntryDirection, NormalBalance, TransactionStatus
from app.models.household import Household
from app.models.lending import Lending
from app.models.notification import Notification
from app.models.transaction import Transaction, TransactionLine
from app.services.debt_schedule import (
    Charge,
    Debt,
    Level,
    Sent,
    climbed_level,
    next_step,
    oldest_unpaid,
)
from app.services.hidden_amounts import KEY_INFO, attach_key, hidden_for_lines
from app.services.lending_reminders import KIND as LENDING_KIND
from app.services.lending_reminders import fmt_date, owed_for
from app.services.todo_alerts import local_now

RECEIVABLES = "1300"
KIND = "debt_reminder"
LOOKAHEAD_DAYS = 60
MAX_HISTORY = 50
# rows that went (or are going, or tried to); queued and cancelled ones never went
WENT = ("sent", "sending", "failed")
ZERO = Decimal(0)
MIXED = "entries in more than one currency"


async def is_receivable(session: AsyncSession, account: Account) -> bool:
    """Active, not a heading, and somewhere below the account coded 1300 (not 1300 itself)."""
    if not account.is_active:
        return False
    rows = (
        await session.execute(
            select(Account.id, Account.parent_account_id, Account.code).where(
                Account.household_id == account.household_id
            )
        )
    ).all()
    parent_of = {i: p for i, p, _ in rows}
    if account.id in parent_of.values():  # a heading: its sub-accounts are the receivables
        return False
    code_of = {i: c for i, _, c in rows}
    above, seen = account.parent_account_id, set()
    while above is not None and above not in seen:
        if code_of.get(above) == RECEIVABLES:
            return True
        seen.add(above)
        above = parent_of.get(above)
    return False


async def loan_for(session: AsyncSession, account_id: uuid.UUID) -> Lending | None:
    return (
        await session.execute(select(Lending).where(Lending.account_id == account_id).limit(1))
    ).scalar_one_or_none()


def set_contacts(debtor: Debtor, email: str | None, phone: str | None) -> None:
    """The contact rule, the same on the setup screen and the loan screen: a new email (or none)
    only raises the link version, so links sent to the old address stop working (a stop stays tied
    to the address it came from); a new phone (or none) only clears the WhatsApp agreement."""
    if (email or None) != (debtor.email or None):
        debtor.link_version = (debtor.link_version or 0) + 1
    if (phone or None) != (debtor.phone or None):
        debtor.whatsapp_consent_at = None
    debtor.email, debtor.phone = email, phone


async def _currency(session: AsyncSession, household_id: uuid.UUID, account: Account) -> str:
    if account.currency:
        return account.currency
    base = (
        await session.execute(select(Household.base_currency).where(Household.id == household_id))
    ).scalar_one_or_none()
    return base or ""


async def account_debt(
    session: AsyncSession, household_id: uuid.UUID, account: Account, debtor: Debtor, today: date
) -> Debt | None:
    """What the account is owed; None when its counted entries are in more than one currency.

    Nothing is converted: such an account cannot be reminded (the sender skips it, and the setup
    cannot be switched on) until it is kept in one currency.
    """
    loan = await loan_for(session, account.id)
    if loan is not None:
        owed = (await owed_for(session, [loan.id]))[loan.id]
        due = loan.due_on if owed > 0 else None
        return Debt(owed=owed, due_on=due, currency=loan.currency)

    rows = (
        await session.execute(
            select(
                TransactionLine.id,
                TransactionLine.direction,
                TransactionLine.primary_amount,
                TransactionLine.hidden_enc,
                Transaction.id,
                Transaction.date,
                Transaction.is_opening,
                Transaction.currency,
            )
            .join(Transaction, Transaction.id == TransactionLine.transaction_id)
            .where(
                Transaction.household_id == household_id,
                Transaction.status == TransactionStatus.posted,
                Transaction.deleted_at.is_(None),
                TransactionLine.account_id == account.id,
            )
        )
    ).all()
    hidden: dict[uuid.UUID, Decimal] = {}
    if any(r[3] is not None for r in rows):
        if KEY_INFO not in session.info:
            await attach_key(session, household_id)
        # view=None: every hidden part, in full
        hidden = await hidden_for_lines(
            session, [r[0] for r in rows if r[3] is not None], view=None
        )

    opening_on = debtor.owed_since or account.created_at.date()
    sign_debit = 1 if account.normal_balance is NormalBalance.debit else -1
    # net per entry, so an entry with lines on both sides of the account counts once
    by_entry: dict[uuid.UUID, tuple[date, Decimal]] = {}
    currencies = {account.currency} if account.currency else set()
    for line_id, direction, primary, _, txn_id, on, is_opening, currency in rows:
        day = opening_on if is_opening else on
        if day > today:
            continue
        currencies.add(currency)
        amount = Decimal(primary) + hidden.get(line_id, ZERO)
        signed = amount if direction is EntryDirection.debit else -amount
        prev = by_entry.get(txn_id, (day, ZERO))
        by_entry[txn_id] = (day, prev[1] + signed * sign_debit)

    charges = [Charge(day, net) for day, net in by_entry.values() if net > 0]
    paid = sum((-net for _, net in by_entry.values() if net < 0), ZERO)
    if len(currencies) > 1:
        return None
    owed, due = oldest_unpaid(charges, paid, debtor.term_days)
    if currencies:
        currency = next(iter(currencies))
    else:
        currency = await _currency(session, household_id, account)
    return Debt(owed=owed, due_on=due, currency=currency)


@dataclass(frozen=True)
class HistoryRow:
    at: datetime
    level: int | None
    label: str
    channel: str
    status: str


_LENDING_LEVEL = {"before": 0, "due": 0, "overdue": 1}


def _lending_label(stage: str | None, n: int | None) -> str:
    if stage == "before":
        return "heads-up"
    if stage == "due":
        return "due day"
    return f"overdue {n}" if n else "overdue"


async def _went(
    session: AsyncSession, debtor_id: uuid.UUID | None, loan_id: uuid.UUID | None
) -> list[Notification]:
    subjects = []
    if debtor_id is not None:
        subjects.append((Notification.kind == KIND) & (Notification.subject_id == debtor_id))
    if loan_id is not None:
        subjects.append((Notification.kind == LENDING_KIND) & (Notification.subject_id == loan_id))
    if not subjects:
        return []
    cond = subjects[0] if len(subjects) == 1 else subjects[0] | subjects[1]
    return list(
        (
            await session.execute(
                select(Notification)
                .where(cond, Notification.status.in_(WENT))
                .order_by(Notification.send_at.desc(), Notification.id.desc())
            )
        ).scalars()
    )


def _level_of(row: Notification) -> int | None:
    if row.kind == LENDING_KIND:
        return _LENDING_LEVEL.get(row.stage or "")
    try:
        return int(row.stage) if row.stage is not None else None
    except ValueError:
        return None


async def sent_and_history(
    session: AsyncSession,
    debtor_id: uuid.UUID | None,
    loan_id: uuid.UUID | None,
    tz: str | None = None,
) -> tuple[list[Sent], list[HistoryRow]]:
    """What counts as sent for the schedule, and the newest 50 for the history list.

    Old loan reminders count as level 0 (before/due) or 1 (overdue) and never toward Final's limit.
    A failed send is listed but does not count as sent. The day of a send is the sender's local day
    (``tz``; UTC when none); one step sent on two channels counts once.
    """
    rows = await _went(session, debtor_id, loan_id)
    sent: list[Sent] = []
    history: list[HistoryRow] = []
    for row in rows:
        level = _level_of(row)
        if row.status != "failed" and level is not None and row.for_date is not None:
            item = (local_now(row.send_at, tz).date(), level, row.for_date)
            if item not in sent:
                sent.append(item)
        if len(history) < MAX_HISTORY:
            label = (
                _lending_label(row.stage, row.stage_number)
                if row.kind == LENDING_KIND
                else f"level {level}"
            )
            history.append(HistoryRow(row.send_at, level, label, row.channel, row.status))
    return sent, history


def current_level(
    debt: Debt | None,
    today: date,
    levels: tuple[Level, ...],
    hold_level: int | None,
    raised_level: int | None,
) -> int | None:
    """The level the schedule uses today: None when nothing is owed, 0 while nothing is late."""
    if debt is None or debt.owed <= 0 or debt.due_on is None:
        return None
    days_late = (today - debt.due_on).days
    if days_late <= 0:
        return 0
    effective = climbed_level(days_late, levels)
    if hold_level is not None and effective is not None:
        effective = min(effective, max(hold_level, 1))
    if raised_level is not None:
        effective = raised_level if effective is None else max(effective, raised_level)
    return effective if effective is not None else 0


def why(debt: Debt | None, today: date) -> str:
    if debt is None:
        return MIXED
    if debt.owed <= 0:
        return "nothing owed"
    if debt.due_on is None:
        return "no due date"
    days_late = (today - debt.due_on).days
    if days_late <= 0:
        return f"next due: {fmt_date(debt.due_on)}"
    return f"oldest unpaid: {fmt_date(debt.due_on)}, {days_late} days late"


def next_on(
    debt: Debt,
    today: date,
    levels: tuple[Level, ...],
    heads_up: bool,
    debtor: Debtor,
    sent: list[Sent],
) -> date | None:
    """The first day in the next 60 on which a reminder would go, if nothing changes."""
    for i in range(LOOKAHEAD_DAYS):
        day = today + timedelta(days=i)
        step = next_step(
            debt,
            day,
            levels,
            heads_up,
            debtor.hold_level,
            debtor.raised_level,
            debtor.paused_until,
            debtor.ended_for,
            sent,
        )
        if step is not None:
            return day
    return None
