"""Money lent: who the lender is and the one wording every reminder uses.

A loan's contacts, the borrower's stops and the stop-link version live on the loan account's
reminder setup (``Debtor``); so do every other receivable's. The stop link of a loan keeps the loan
id and its old label, so links already sent still work; any other account's link carries the
setup's id under its own label."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, delete, func, or_, select

from app.core import db as core_db
from app.core.config import settings
from app.core.crypto import derive_key
from app.models.debtor import Debtor
from app.models.enums import MemberStatus
from app.models.household import Household, HouseholdMember
from app.models.lending import LEND, REPAY, WRITE_OFF, Lending, LendingEntry, LendingReminder
from app.models.user import AppUser

log = logging.getLogger(__name__)


@dataclass
class Lender:
    name: str
    email: str | None
    time_zone: str | None
    user_id: uuid.UUID | None = None


@dataclass
class Message:
    subject: str
    text: str


def _lender(user: AppUser) -> Lender:
    return Lender(name=(user.display_name or "").strip() or user.email or "the lender", email=user.email, time_zone=user.time_zone, user_id=user.id)


async def lender_for(session, ln: Lending) -> Lender:
    """The loan's creator while they are still an active member of the organization; otherwise
    (account gone, or they left) the household's first active owner.

    Plain selects only, so it works on a request session and on the system session alike."""
    return await _sender(session, ln.household_id, ln.created_by)


async def sender_for(session, d: Debtor, loan: Lending | None) -> Lender:
    """Who reminders on this setup go out for: a loan's lender, otherwise the person who switched
    the setup on while still an active member, else the household's first active owner."""
    if loan is not None:
        return await lender_for(session, loan)
    return await _sender(session, d.household_id, d.set_up_by)


async def _sender(session, household_id: uuid.UUID, preferred: uuid.UUID | None) -> Lender:
    user = None
    if preferred is not None:
        user = (await session.execute(
            select(AppUser)
            .join(HouseholdMember, HouseholdMember.user_id == AppUser.id)
            .where(AppUser.id == preferred, HouseholdMember.household_id == household_id,
                   HouseholdMember.status == MemberStatus.active)
        )).scalar_one_or_none()
    if user is None:
        user = (await session.execute(
            select(AppUser)
            .join(HouseholdMember, HouseholdMember.user_id == AppUser.id)
            .where(HouseholdMember.household_id == household_id,
                   HouseholdMember.org_role == "owner",
                   HouseholdMember.status == MemberStatus.active)
            .order_by(HouseholdMember.created_at, HouseholdMember.id)
            .limit(1)
        )).scalar_one_or_none()
    if user is None:
        return Lender(name="the lender", email=None, time_zone=None)
    return _lender(user)


def is_stopped(d: Debtor | None) -> bool:
    """The person asked to stop from the address the setup has now. Every address that ever stopped
    is kept, so changing the email back to one of them never restarts reminders."""
    return d is not None and d.email is not None and d.email in (d.stops or {})


def stopped_on(d: Debtor | None) -> date | None:
    """The day the current address stopped reminders (UTC), or None."""
    if not is_stopped(d):
        return None
    return datetime.fromisoformat(d.stops[d.email]).astimezone(UTC).date()


def record_stop(d: Debtor, at: datetime) -> None:
    """The person stops reminders to the address the setup has now (kept with the others)."""
    if d.email is not None and not is_stopped(d):
        d.stops = {**(d.stops or {}), d.email: at.astimezone(UTC).isoformat()}


_URLISH = re.compile(r"(?i)\b(?:https?://|www\.)\S+")


def clean_name(name: str | None, fallback: str) -> str:
    """A name safe to put in an automatic message or a From header: no links, one line."""
    text = _URLISH.sub("", name or "")
    text = " ".join(text.replace("\r", " ").replace("\n", " ").split())
    return text or fallback


def fmt_money(amount: Decimal, currency: str) -> str:
    return f"{Decimal(amount):,.2f} {currency}"


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fmt_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def fmt_short_date(d: date, today: date) -> str:
    """'1 Dec' within the current year, '1 Dec 2025' for an earlier one."""
    return f"{d.day} {MONTHS[d.month - 1]}" if d.year == today.year else fmt_date(d)


def render(person: str, owed: Decimal, currency: str, due_on: date | None, today: date, lender: str,
           interest_rate: Decimal | None, *, footer: str | None = None) -> Message:
    """The reminder. The amount is what is outstanding; interest is only mentioned, never added."""
    amount = fmt_money(owed, currency)
    if due_on is None:
        line = f"This is a friendly reminder that {amount} is still outstanding."
    elif due_on >= today:
        line = f"This is a friendly reminder that {amount} is due on {fmt_date(due_on)}."
    else:
        line = f"This is a friendly reminder that {amount} was due on {fmt_date(due_on)} and is still outstanding."
    lines = [f"Hello {person},", "", line]
    if interest_rate is not None:
        lines.append(f"As agreed, interest is {Decimal(interest_rate).normalize():f}% a year.")
    lines += ["", "Thank you,", lender]
    if footer:
        lines.append(footer)
    return Message(subject=f"A reminder about the money from {lender}", text="\n".join(lines))


ZERO = Decimal(0)


def totals(entries) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """(lent, repaid, written off, interest received)."""
    lent = sum((Decimal(e.principal) for e in entries if e.kind == LEND), ZERO)
    repaid = sum((Decimal(e.principal) for e in entries if e.kind == REPAY), ZERO)
    written = sum((Decimal(e.principal) for e in entries if e.kind == WRITE_OFF), ZERO)
    interest = sum((Decimal(e.interest) for e in entries if e.kind == REPAY), ZERO)
    return lent, repaid, written, interest


async def owed_for(session, lending_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """What is still outstanding on each loan (lent - repaid - written off); an unknown id is 0."""
    owed = {i: ZERO for i in lending_ids}
    if not lending_ids:
        return owed
    rows = (await session.execute(select(LendingEntry).where(LendingEntry.lending_id.in_(lending_ids)))).scalars()
    by_loan: dict[uuid.UUID, list[LendingEntry]] = {}
    for e in rows:
        by_loan.setdefault(e.lending_id, []).append(e)
    for lid, entries in by_loan.items():
        lent, repaid, written, _ = totals(entries)
        owed[lid] = lent - repaid - written
    return owed


# --- the borrower's link ---------------------------------------------------------------------

# a loan's links: the loan id under the label every link already sent was made with
_LINK_LABEL = b"worthwise-borrower-link"
# every other receivable's links: the setup's id
_DEBTOR_LABEL = b"countpanda-debtor-link"


def _mac(subject_id: uuid.UUID, version: int, label: bytes = _LINK_LABEL) -> str:
    raw = hmac.new(derive_key(label), f"{subject_id}:{version}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def borrower_token(lending_id: uuid.UUID, version: int) -> str:
    return f"{lending_id}.{_mac(lending_id, version)}"


def debtor_token(debtor_id: uuid.UUID, version: int) -> str:
    return f"{debtor_id}.{_mac(debtor_id, version, _DEBTOR_LABEL)}"


def borrower_link(lending_id: uuid.UUID, version: int) -> str:
    return f"{settings.frontend_base_url}/borrower?token={borrower_token(lending_id, version)}"


def debtor_link(debtor_id: uuid.UUID, version: int) -> str:
    return f"{settings.frontend_base_url}/borrower?token={debtor_token(debtor_id, version)}"


def stop_link(d: Debtor, loan: Lending | None) -> str:
    """The stop link for this setup: a loan's keeps the loan id (old links verify); any other
    account's carries the setup's id."""
    if loan is not None:
        return borrower_link(loan.id, d.link_version or 0)
    return debtor_link(d.id, d.link_version or 0)


async def find_by_token(token: str) -> Debtor | None:
    """The reminder setup a link belongs to (a loan's, by the loan id; any other, by its own id),
    or None for anything malformed, unknown, wrong or out of date, and for an organization that
    has been closed."""
    try:
        head, sep, mac = token.partition(".")
        if not sep or not mac:
            return None
        subject_id = uuid.UUID(head)
        supplied = mac.encode("ascii")
    except (ValueError, AttributeError, UnicodeEncodeError):
        return None
    async with core_db.system_session() as s:
        ln = (await s.execute(
            select(Lending).join(Household, Household.id == Lending.household_id)
            .where(Lending.id == subject_id, Household.is_active.is_(True))
        )).scalar_one_or_none()
        if ln is not None:
            d = (await s.execute(
                select(Debtor).where(Debtor.account_id == ln.account_id)
            )).scalar_one_or_none()
            label = _LINK_LABEL
        else:
            d = (await s.execute(
                select(Debtor).join(Household, Household.id == Debtor.household_id)
                .where(Debtor.id == subject_id, Household.is_active.is_(True))
            )).scalar_one_or_none()
            label = _DEBTOR_LABEL
        if d is None:
            return None
        expected = _mac(subject_id, d.link_version or 0, label).encode("ascii")
        if not hmac.compare_digest(supplied, expected):
            return None
        s.expunge(d)
        return d


# --- the automatic email schedule ------------------------------------------------------------

SEND_FROM_HOUR = 9  # the lender's local time; the household digest's reminders.SEND_FROM_HOUR is 7
BEFORE_DAYS = 3
OVERDUE_EVERY_DAYS = 7
OVERDUE_CAP = 6
EMAIL = "email"
WHATSAPP = "whatsapp"

Stage = tuple[str, int | None]


def current_stage(due_on: date, today: date) -> Stage | None:
    """The stage that is due today. An overdue stage stays current for its whole week, so a run missed
    on its first day still sends it (once); a stage before the latest one is never sent late."""
    if today == due_on - timedelta(days=BEFORE_DAYS):
        return ("before", None)
    if today == due_on:
        return ("due", None)
    n = (today - due_on).days // OVERDUE_EVERY_DAYS
    if 1 <= n <= OVERDUE_CAP:
        return ("overdue", n)
    return None


def _stage_dates(due_on: date):
    yield due_on - timedelta(days=BEFORE_DAYS), ("before", None)
    yield due_on, ("due", None)
    for n in range(1, OVERDUE_CAP + 1):
        yield due_on + timedelta(days=OVERDUE_EVERY_DAYS * n), ("overdue", n)


def next_stage_on(due_on: date, today: date, sent: set[Stage]) -> date | None:
    """Today while today's stage is still to go (an overdue stage stays current for a week); otherwise the
    earliest stage date at or after today whose stage has not been sent."""
    current = current_stage(due_on, today)
    if current is not None and current not in sent:
        return today
    return next((d for d, stage in _stage_dates(due_on) if d >= today and stage not in sent), None)


def auto_footer(link: str, lender_name: str) -> str:
    return f"\n--\nStop these reminders: {link}\nAutomated message from countpanda.com, sent for {lender_name}"


# a reminder the owner sends from their own phone or mail: true to say CountPanda prepared it, not that it is automated
MANUAL_FOOTER = "\n--\nReminder sent with CountPanda (countpanda.com)"


KIND = "lending_reminder"


def dedupe_key(lending_id, due_on: date, stage: str, overdue_number: int | None, channel: str) -> str:
    """One automatic reminder per loan, due date, stage and channel."""
    return f"lending:{lending_id}:{due_on.isoformat()}:{stage}:{overdue_number or 0}:{channel}"


def _whatsapp_ready() -> bool:
    from app.services.notifications import whatsapp_ready

    return whatsapp_ready(KIND)


def _whatsapp_ok(d: Debtor | None) -> bool:
    """WhatsApp only with the switch on and configured, a number and the person's agreement."""
    return bool(_whatsapp_ready() and d is not None and d.phone
                and d.whatsapp_consent_at is not None)


def _whatsapp_candidate() -> list:
    if not _whatsapp_ready():
        return []
    return [and_(Debtor.phone.is_not(None), Debtor.phone != "",
                 Debtor.whatsapp_consent_at.is_not(None))]


def _local_now(now: datetime, tz: str | None) -> datetime:
    from app.services.todo_alerts import local_now

    return local_now(now, tz)


def _day_bounds(day: date, tz: str | None) -> tuple[datetime, datetime]:
    """The instants a local day starts and ends, in the zone given (UTC when none or unknown)."""
    try:
        zone = ZoneInfo(tz) if tz else UTC
    except (ZoneInfoNotFoundError, ValueError, OSError):
        zone = UTC
    start = datetime.combine(day, time(0), tzinfo=zone)
    end = datetime.combine(day + timedelta(days=1), time(0), tzinfo=zone)
    return start, end


async def _queued_today(session, lending_id: uuid.UUID, channel: str, today: date, tz: str | None,
                        except_id: uuid.UUID | None = None, statuses: tuple[str, ...] | None = None) -> bool:
    """A reminder for this loan and channel already meant for the lender's local day, whatever its due date
    or stage (one message a day at most, even after a due date is moved)."""
    from app.models.notification import Notification

    start, end = _day_bounds(today, tz)
    q = select(Notification.id).where(
        Notification.kind == KIND, Notification.subject_id == lending_id, Notification.channel == channel,
        Notification.send_at >= start, Notification.send_at < end,
    )
    if except_id is not None:
        q = q.where(Notification.id != except_id)
    if statuses is not None:
        q = q.where(Notification.status.in_(statuses))
    return (await session.execute(q.limit(1))).first() is not None


async def _emails_today(session, now: datetime) -> dict[uuid.UUID, int]:
    """Automatic borrower emails each organization has had queued today (UTC day), cancelled ones aside."""
    from app.models.notification import Notification

    start, end = _day_bounds(now.astimezone(UTC).date(), None)
    rows = (await session.execute(
        select(Notification.household_id, func.count()).where(
            Notification.kind == KIND, Notification.channel == EMAIL, Notification.status != "cancelled",
            Notification.send_at >= start, Notification.send_at < end,
        ).group_by(Notification.household_id)
    )).all()
    return {hh: n for hh, n in rows}


@dataclass
class _Planned:
    household_id: uuid.UUID
    user_id: uuid.UUID
    lending_id: uuid.UUID
    due_on: date
    stage: str
    overdue_number: int | None
    channel: str


async def produce(now: datetime) -> int:
    """Queue today's stage for every loan on automatic reminders, once per channel; nothing is sent here."""
    from app.models.notification import Notification
    from app.services.nominees import scoped_session
    from app.services.notifications import queue

    planned: list[_Planned] = []
    async with core_db.system_session() as s:
        pairs = list((await s.execute(
            select(Lending, Debtor)
            .join(Debtor, Debtor.account_id == Lending.account_id)
            .join(Household, Household.id == Lending.household_id).where(
                Debtor.enabled.is_(True), Lending.due_on.is_not(None),
                or_(and_(Debtor.email.is_not(None), Debtor.email != ""), *_whatsapp_candidate()),
                Household.is_active.is_(True),
            ).order_by(Lending.household_id, Lending.due_on, Lending.id)
        )).tuples())
        pairs = [(ln, d) for ln, d in pairs if not is_stopped(d)]
        owed = await owed_for(s, [ln.id for ln, _ in pairs])
        emails = await _emails_today(s, now)
        capped: set[uuid.UUID] = set()
        for ln, d in pairs:
            if owed[ln.id] <= 0:
                continue
            lender = await lender_for(s, ln)
            if lender.user_id is None:  # nobody left to send on behalf of
                log.warning("borrower reminder skipped, no lender: lending %s", ln.id)
                continue
            local = _local_now(now, lender.time_zone)
            if local.hour < SEND_FROM_HOUR:
                continue
            today = local.date()
            stage = current_stage(ln.due_on, today)
            if stage is None:
                continue
            channels = ([EMAIL] if d.email else []) + ([WHATSAPP] if _whatsapp_ok(d) else [])
            for channel in channels:
                key = dedupe_key(ln.id, ln.due_on, stage[0], stage[1], channel)
                if (await s.execute(select(Notification.id).where(Notification.dedupe_key == key))).first() is not None:
                    continue
                if await _queued_today(s, ln.id, channel, today, lender.time_zone):
                    continue
                if channel == EMAIL:
                    if emails.get(ln.household_id, 0) >= settings.borrower_emails_per_day:
                        if ln.household_id not in capped:
                            capped.add(ln.household_id)
                            log.warning("borrower emails for household %s reached %s today; the rest wait",
                                        ln.household_id, settings.borrower_emails_per_day)
                        continue
                    emails[ln.household_id] = emails.get(ln.household_id, 0) + 1
                planned.append(_Planned(ln.household_id, lender.user_id, ln.id, ln.due_on, stage[0], stage[1], channel))
    added = 0
    for p in planned:
        session = await scoped_session(p.household_id, p.user_id)
        try:
            if await queue(session, household_id=p.household_id, kind=KIND, subject_id=p.lending_id, channel=p.channel,
                           dedupe_key=dedupe_key(p.lending_id, p.due_on, p.stage, p.overdue_number, p.channel),
                           send_at=now, user_id=p.user_id, for_date=p.due_on, stage=p.stage, stage_number=p.overdue_number):
                added += 1
            await session.commit()
        finally:
            await session.close()
    return added


async def prepare(session, row, now: datetime):
    """The reminder as it should go now (re-read, locked), or None when it is no longer wanted."""
    from app.services.notifications import Outgoing, whatsapp_template_for

    ln = (await session.execute(select(Lending).where(Lending.id == row.subject_id).with_for_update())).scalar_one_or_none()
    if ln is None:
        return None
    d = (await session.execute(
        select(Debtor).where(Debtor.account_id == ln.account_id).with_for_update()
    )).scalar_one_or_none()
    if d is None or is_stopped(d) or not d.enabled:
        return None
    if ln.due_on is None or ln.due_on != row.for_date:
        return None
    owed = (await owed_for(session, [ln.id])).get(ln.id, ZERO)
    if owed <= 0:
        return None
    lender = await lender_for(session, ln)
    if lender.user_id is None:
        return None
    today = _local_now(now, lender.time_zone).date()
    if current_stage(ln.due_on, today) != (row.stage, row.stage_number):
        return None  # its day has passed: the wording would be wrong
    if await _queued_today(session, ln.id, row.channel, today, lender.time_zone, except_id=row.id, statuses=("sent", "sending")):
        return None
    name = clean_name(lender.name, "the lender")
    person = clean_name(ln.person, "there")
    if row.channel == WHATSAPP:
        if not _whatsapp_ok(d):
            return None
        return Outgoing(WHATSAPP, d.phone,
                        params=[person, fmt_money(owed, ln.currency), fmt_date(ln.due_on), name],
                        template=whatsapp_template_for(KIND))
    if not d.email:
        return None
    msg = render(person, owed, ln.currency, ln.due_on, today, name, ln.interest_rate,
                 footer=auto_footer(stop_link(d, ln), name))
    return Outgoing(EMAIL, d.email, msg.subject, msg.text, reply_to=lender.email,
                    from_name=f"{name} via CountPanda")


async def purge_old_records(now: datetime) -> int:
    """Automatic reminder records the old sender left in lending_reminder (copied into the queue by
    the upgrade) go after RETENTION_DAYS, like the queue's own; a lender's manual records stay."""
    from app.services.notifications import RETENTION_DAYS, _scoped

    cutoff = now - timedelta(days=RETENTION_DAYS)
    old = (LendingReminder.how == "auto", LendingReminder.created_at < cutoff)
    async with core_db.system_session() as s:
        households = (await s.execute(
            select(LendingReminder.household_id, Household.owner_user_id)
            .join(Household, Household.id == LendingReminder.household_id).where(*old).distinct()
        )).all()
    gone = 0
    for household_id, owner_id in households:
        session = await _scoped(household_id, owner_id)
        try:
            result = await session.execute(
                delete(LendingReminder).where(LendingReminder.household_id == household_id, *old))
            gone += result.rowcount or 0
            await session.commit()
        finally:
            await session.close()
    return gone
