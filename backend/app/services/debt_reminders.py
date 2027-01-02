"""Reminders to people who owe you (kind ``debt_reminder``): tenants, customers and borrowers.

Every receivable account whose reminder setup is switched on is looked at on each timer round.
At 09:00 in the sender's time zone, the step the schedule gives for today
(``debt_schedule.next_step``) is queued, by email and, when WhatsApp is ready and the person
agreed, by WhatsApp. Nothing is sent here: at send time ``prepare`` re-reads the setup under a
row lock and checks everything again.

The sender is the person who switched the setup on while still an active member, else the
organisation's first active owner. A loan's old ``lending_reminder`` rows count as sent (they are
the loan's history); nothing new is queued under that kind.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import String, and_, cast, or_, select, update

from app.core import db as core_db
from app.core.config import settings
from app.models.account import Account
from app.models.debtor import Debtor
from app.models.household import Household
from app.models.lending import Lending
from app.models.notification import Notification
from app.services import lending_reminders as lr
from app.services.debt_accounts import account_debt, loan_for, sent_and_history
from app.services.debt_schedule import Debt, Level, Sent, Step, final_reached, next_step
from app.services.debt_wording import Values, email_text, load_settings, render
from app.services.todo_alerts import local_now

log = logging.getLogger(__name__)

KIND = "debt_reminder"
SEND_FROM_HOUR = 9  # the sender's local time
EMAIL = "email"
WHATSAPP = "whatsapp"
# rows that freed their key for a later day's try of the same step (they never reached anyone)
RETRIABLE = ("failed", "cancelled")


def dedupe_key(debtor_id, due_on: date, level: int, n: int, channel: str) -> str:
    """One reminder per setup, oldest unpaid due date, level, repeat number and channel."""
    return f"debt:{debtor_id}:{due_on.isoformat()}:{level}:{n}:{channel}"


def whatsapp_template(level: int) -> str:
    """The fixed Meta template for a level."""
    return f"debt_level_{level}"


def whatsapp_ready() -> bool:
    """WhatsApp is switched on and configured (the templates are fixed by level)."""
    return bool(
        settings.whatsapp_enabled
        and settings.whatsapp_token.strip()
        and settings.whatsapp_phone_number_id.strip()
    )


def whatsapp_ok(d: Debtor | None) -> bool:
    """WhatsApp only when ready, with a number and the person's agreement."""
    return bool(
        whatsapp_ready() and d is not None and d.phone and d.whatsapp_consent_at is not None
    )


def _contact_candidate():
    """SQL: a setup someone can be reached on."""
    reach = [and_(Debtor.email.is_not(None), Debtor.email != "")]
    if whatsapp_ready():
        reach.append(
            and_(
                Debtor.phone.is_not(None),
                Debtor.phone != "",
                Debtor.whatsapp_consent_at.is_not(None),
            )
        )
    return or_(*reach)


@dataclass
class _State:
    """Everything the schedule needs for one setup, today."""

    debtor: Debtor
    loan: Lending | None
    sender: lr.Lender
    local: datetime
    debt: Debt | None  # None: entries in more than one currency (never reminded)
    levels: tuple[Level, ...]
    heads_up: bool
    wording: dict[int, tuple[str, str]]
    sent: list[Sent]

    @property
    def today(self) -> date:
        return self.local.date()

    def step(self, sent: list[Sent] | None = None) -> Step | None:
        if self.debt is None:
            return None
        d = self.debtor
        return next_step(
            self.debt,
            self.today,
            self.levels,
            self.heads_up,
            d.hold_level,
            d.raised_level,
            d.paused_until,
            d.ended_for,
            self.sent if sent is None else sent,
        )


async def _state(session, d: Debtor, now: datetime, from_hour: int = 0) -> _State | None:
    """The setup as the schedule sees it now; None when there is nobody to send for, when its
    account is archived, or when it is not yet ``from_hour`` in the sender's zone."""
    loan = await loan_for(session, d.account_id)
    sender = await lr.sender_for(session, d, loan)
    if sender.user_id is None:
        log.warning("debt reminder skipped, nobody to send for: debtor %s", d.id)
        return None
    local = local_now(now, sender.time_zone)
    if local.hour < from_hour:
        return None
    account = (
        await session.execute(select(Account).where(Account.id == d.account_id))
    ).scalar_one_or_none()
    if account is None or not account.is_active:
        return None  # an archived account is never reminded
    debt = await account_debt(session, d.household_id, account, d, local.date())
    levels, heads_up, wording = await load_settings(session, d.household_id)
    sent, _ = await sent_and_history(session, d.id, loan.id if loan else None, sender.time_zone)
    return _State(d, loan, sender, local, debt, levels, heads_up, wording, sent)


async def _went_today(
    session,
    st: _State,
    channel: str,
    *,
    except_id: uuid.UUID | None = None,
    statuses: tuple[str, ...] | None = None,
) -> bool:
    """A reminder on this channel already meant for the sender's local day (either kind), whatever
    its due date or level: one a day at most, even after the oldest charge changes."""
    start, end = lr.day_bounds(st.today, st.sender.time_zone)
    subjects = [and_(Notification.kind == KIND, Notification.subject_id == st.debtor.id)]
    if st.loan is not None:
        subjects.append(and_(Notification.kind == lr.KIND, Notification.subject_id == st.loan.id))
    q = select(Notification.id).where(
        or_(*subjects),
        Notification.channel == channel,
        Notification.send_at >= start,
        Notification.send_at < end,
    )
    if except_id is not None:
        q = q.where(Notification.id != except_id)
    if statuses is not None:
        q = q.where(Notification.status.in_(statuses))
    return (await session.execute(q.limit(1))).first() is not None


async def _free_key(session, key: str, before: datetime) -> None:
    """A step whose earlier row never reached anyone (failed, or cancelled at send time) on an
    earlier day may be tried again: that row keeps its history under a longer key."""
    await session.execute(
        update(Notification)
        .where(
            Notification.dedupe_key == key,
            Notification.status.in_(RETRIABLE),
            Notification.send_at < before,
        )
        .values(dedupe_key=Notification.dedupe_key + ":" + cast(Notification.id, String))
        .execution_options(synchronize_session=False)
    )


def _channels(d: Debtor) -> list[str]:
    return ([EMAIL] if d.email else []) + ([WHATSAPP] if whatsapp_ok(d) else [])


async def _produce_one(
    session,
    debtor_id: uuid.UUID,
    now: datetime,
    emails: dict[uuid.UUID, int],
    capped: set[uuid.UUID],
) -> int:
    from app.services.notifications import queue

    d = (await session.execute(select(Debtor).where(Debtor.id == debtor_id))).scalar_one_or_none()
    if d is None or not d.enabled or lr.is_stopped(d):
        return 0
    st = await _state(session, d, now, SEND_FROM_HOUR)
    if st is None or st.debt is None:
        return 0
    step = st.step()
    if step is None:
        debt = st.debt
        if (
            debt.owed > 0
            and debt.due_on is not None
            and d.ended_for != debt.due_on
            and final_reached(debt, st.levels, st.sent)
        ):
            # Final's limit reached for this charge: the morning email tells the owner once
            d.ended_for = debt.due_on
            d.ended_noted = False
        return 0
    start_of_today, _ = lr.day_bounds(st.today, st.sender.time_zone)
    added = 0
    for channel in _channels(d):
        if await _went_today(session, st, channel):
            continue
        if channel == EMAIL and emails.get(d.household_id, 0) >= settings.borrower_emails_per_day:
            if d.household_id not in capped:
                capped.add(d.household_id)
                log.warning(
                    "reminder emails for household %s reached %s today; the rest wait",
                    d.household_id,
                    settings.borrower_emails_per_day,
                )
            continue
        key = dedupe_key(d.id, st.debt.due_on, step.level, step.n, channel)
        await _free_key(session, key, start_of_today)
        if await queue(
            session,
            household_id=d.household_id,
            kind=KIND,
            subject_id=d.id,
            channel=channel,
            dedupe_key=key,
            send_at=now,
            user_id=st.sender.user_id,
            for_date=st.debt.due_on,
            stage=str(step.level),
            stage_number=step.n,
        ):
            added += 1
            if channel == EMAIL:
                emails[d.household_id] = emails.get(d.household_id, 0) + 1
    return added


async def produce(now: datetime) -> int:
    """Queue today's step for every switched-on setup, once per channel; nothing is sent here."""
    from app.services.nominees import scoped_session

    # The system role may not read accounts (names, balances): the archived-account check happens in
    # the household's own session, in _state. Joining account here failed on the server from 0042 on.
    async with core_db.system_session() as s:
        candidates = (
            await s.execute(
                select(Debtor.id, Debtor.household_id, Household.owner_user_id)
                .join(Household, Household.id == Debtor.household_id)
                .where(
                    Debtor.enabled.is_(True),
                    Household.is_active.is_(True),
                    _contact_candidate(),
                )
                .order_by(Debtor.household_id, Debtor.created_at, Debtor.id)
            )
        ).all()
        emails = await lr._emails_today(s, now, (KIND, lr.KIND))
    capped: set[uuid.UUID] = set()
    added = 0
    for debtor_id, household_id, owner_id in candidates:
        session = await scoped_session(household_id, owner_id)
        try:
            added += await _produce_one(session, debtor_id, now, emails, capped)
            await session.commit()
        except Exception:  # noqa: BLE001 - one account must not stop the others
            log.exception("debt reminder for debtor %s could not be queued", debtor_id)
            await session.rollback()
        finally:
            await session.close()
    return added


def _values(st: _State, name: str, sender: str) -> Values:
    debt = st.debt
    days_late = (st.today - debt.due_on).days
    rate = st.loan.interest_rate if st.loan is not None else None
    return Values(
        name=name,
        amount_owed=lr.fmt_money(debt.owed, debt.currency),
        oldest_date=lr.fmt_date(debt.due_on) if days_late > 0 else "",
        days_late=str(max(days_late, 0)),
        due_date=lr.fmt_date(debt.due_on),
        interest_rate=f"{Decimal(rate).normalize():f}%" if rate is not None else "",
        your_name=sender,
    )


async def prepare(session, row, now: datetime):
    """The reminder as it should go now (re-read, locked), or None when it is no longer wanted."""
    from app.services.notifications import Outgoing

    d = (
        await session.execute(select(Debtor).where(Debtor.id == row.subject_id).with_for_update())
    ).scalar_one_or_none()
    if d is None or not d.enabled or lr.is_stopped(d):
        return None
    st = await _state(session, d, now)
    if st is None or st.debt is None or st.debt.owed <= 0 or st.debt.due_on != row.for_date:
        return None
    try:
        level = int(row.stage)
    except (TypeError, ValueError):
        return None
    # the other channel of this step may have gone today already: that is this step, not another
    others = [
        x for x in st.sent if not (x[0] == st.today and x[1] == level and x[2] == row.for_date)
    ]
    if st.step(others) != Step(level, row.stage_number):
        return None  # paused, ended, paid down to another charge, or its day has passed
    if await _went_today(session, st, row.channel, except_id=row.id, statuses=("sent", "sending")):
        return None
    sender = lr.clean_name(st.sender.name, "the sender")
    name = lr.clean_name(d.name, "there")
    values = _values(st, name, sender)
    if row.channel == WHATSAPP:
        if not whatsapp_ok(d):
            return None
        return Outgoing(
            WHATSAPP,
            d.phone,
            params=[name, values.amount_owed, values.due_date, sender],
            template=whatsapp_template(level),
        )
    if row.channel != EMAIL or not d.email:
        return None
    subject, body = render(*st.wording[level], values)
    subject, text = email_text(
        subject,
        body,
        f"Automated message from countpanda.com, sent for {sender}",
        lr.stop_link(d, st.loan),
    )
    return Outgoing(
        EMAIL,
        d.email,
        subject,
        text,
        reply_to=st.sender.email,
        from_name=f"{sender} via CountPanda",
    )
