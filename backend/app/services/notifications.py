"""The notification queue: every automated message goes through here.

A feature registers a *kind*: a ``produce`` that queues the rows due now (it never sends) and a
``prepare`` that, at send time, checks the message is still wanted and builds it. The sender, run on
the 15-minute timer, delivers each due row at most once:

1. due rows are found on the read-only system connection;
2. each row is claimed inside its own organisation (``FOR UPDATE SKIP LOCKED``), ``prepare`` is asked,
   and the row is marked ``sending`` and **committed before** anything goes out;
3. the message is delivered, then the row is marked ``sent`` or gets the error.

A crash between 2 and 3 leaves ``sending``; such a row is never tried again (never twice wins over
always delivered). No message text is kept anywhere: rows hold what it was about, when, the address
used and a short error label.
"""

from __future__ import annotations

import logging
import smtplib
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import case, delete, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db as core_db
from app.core.config import settings
from app.models.household import Household
from app.models.notification import Notification

log = logging.getLogger(__name__)

EMAIL = "email"
WHATSAPP = "whatsapp"
INAPP = "inapp"  # shown in the bell; nothing leaves the server
MAX_ATTEMPTS = 3
RETENTION_DAYS = 397  # at least 13 months
BATCH = 500
UNRANKED = 99  # a kind with no rank, or one no longer registered
FINISHED = ("sent", "failed", "cancelled")
# deleted once older than RETENTION_DAYS: finished rows, and sends a crash left unconfirmed
PURGED = (*FINISHED, "sending")


@dataclass
class Outgoing:
    """One message, built at send time."""

    channel: str
    to: str | None
    subject: str = ""
    body: str = ""
    params: list[str] = field(default_factory=list)
    template: str = ""
    reply_to: str | None = None
    from_name: str | None = None


@dataclass
class InAppItem:
    """An in-app alert as the bell shows it, made when the list is read."""

    title: str
    body: str
    link_path: str | None = None


@dataclass
class Kind:
    name: str
    produce: Callable[[datetime], Awaitable[int]]
    prepare: Callable[[AsyncSession, Notification, datetime], Awaitable[Outgoing | None]]
    rank: int = UNRANKED  # lower goes first when more is due than one round sends
    # removes the kind's own records older than RETENTION_DAYS kept outside the queue, if any
    purge: Callable[[datetime], Awaitable[int]] | None = None
    # the bell's text for one of its sent in-app rows, in the reader's own session; None hides the item
    render_inapp: Callable[[AsyncSession, Notification, datetime], Awaitable[InAppItem | None]] | None = None


KINDS: dict[str, Kind] = {}


def rank_order():
    """Each queued row's rank, from the registry; unregistered kinds sort last."""
    ranks = {k.name: k.rank for k in KINDS.values()}
    return case(ranks, value=Notification.kind, else_=UNRANKED) if ranks else literal(UNRANKED)


def register(kind: Kind) -> None:
    KINDS[kind.name] = kind


async def queue(session, *, household_id: uuid.UUID, kind: str, subject_id: uuid.UUID, channel: str, dedupe_key: str,
                send_at: datetime, user_id: uuid.UUID | None = None, for_date: date | None = None,
                stage: str | None = None, stage_number: int | None = None) -> bool:
    """Queue one message; a key already queued (or sent, or cancelled) adds nothing. True when added."""
    stmt = insert(Notification).values(
        id=uuid.uuid4(), household_id=household_id, kind=kind, subject_id=subject_id, channel=channel,
        user_id=user_id, dedupe_key=dedupe_key, for_date=for_date, stage=stage, stage_number=stage_number,
        send_at=send_at, status="queued", attempts=0,
    ).on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(Notification.id)
    return (await session.execute(stmt)).first() is not None


# --- WhatsApp templates ----------------------------------------------------------------------

LEGACY_TEMPLATE_KIND = "lending_reminder"


def whatsapp_template_for(kind: str) -> str:
    """The approved Meta template for this kind; the money-lent reminder may still use the single old setting."""
    name = (settings.whatsapp_templates or {}).get(kind, "")
    if not name and kind == LEGACY_TEMPLATE_KIND:
        name = settings.whatsapp_template
    return (name or "").strip()


def whatsapp_ready(kind: str) -> bool:
    """WhatsApp is switched on, configured, and has a template for this kind."""
    return bool(settings.whatsapp_enabled and settings.whatsapp_token.strip()
                and settings.whatsapp_phone_number_id.strip() and whatsapp_template_for(kind))


# --- errors ----------------------------------------------------------------------------------

def error_label(exc: BaseException) -> str:
    """What went wrong, in a few words: the error's type and its server code. Never its text, which can
    quote the message or the address."""
    label = type(exc).__name__
    if isinstance(exc, smtplib.SMTPResponseException):
        label += f" {exc.smtp_code}"
    elif isinstance(exc, httpx.HTTPStatusError):
        label += f" {exc.response.status_code}"
    return label[:300]


def is_transient(exc: BaseException) -> bool:
    """An error that can pass by itself (network, timeout, a busy server). Anything else, including a
    refused address, a refused template or a bug, is final."""
    if isinstance(exc, smtplib.SMTPResponseException):
        return 400 <= exc.smtp_code < 500
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return True
    if isinstance(exc, smtplib.SMTPException):  # refused recipients and the like (before OSError: they are OSErrors)
        return False
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    return isinstance(exc, (httpx.TransportError, OSError))


# --- the sender ------------------------------------------------------------------------------

async def _scoped(household_id: uuid.UUID, user_id: uuid.UUID):
    from app.services.nominees import scoped_session

    return await scoped_session(household_id, user_id)


async def _claim(row_id: uuid.UUID, household_id: uuid.UUID, user_id: uuid.UUID, active: bool,
                 now: datetime) -> tuple[Outgoing, str, int] | None:
    """Mark the row ``sending`` (committed) and return what to deliver; None when nothing goes out."""
    session = await _scoped(household_id, user_id)
    try:
        row = (await session.execute(
            select(Notification).where(Notification.id == row_id, Notification.status == "queued")
            .with_for_update(skip_locked=True)
        )).scalar_one_or_none()
        if row is None:  # another run has it, or it is no longer queued
            await session.rollback()
            return None
        kind = KINDS.get(row.kind)
        if not active:
            row.status = "cancelled"
        elif kind is None:
            row.status, row.last_error = "failed", "unknown kind"
        else:
            try:
                async with session.begin_nested():
                    out = await kind.prepare(session, row, now)
            except Exception as exc:  # noqa: BLE001 - a bug in one kind fails its row, never the run
                log.warning("notification %s (%s) could not be prepared: %s", row.id, row.kind, error_label(exc))
                row.status, row.last_error = "failed", error_label(exc)
                out = None
            else:
                if out is None:
                    row.status = "cancelled"
                else:
                    row.status, row.attempts, row.to_address = "sending", row.attempts + 1, out.to
                    attempts, kind_name = row.attempts, row.kind
        going = row.status == "sending"
        await session.commit()
        if not going:
            return None
        return out, kind_name, attempts
    finally:
        await session.close()


async def _deliver(out: Outgoing) -> None:
    from app.services import mailer, whatsapp

    if out.channel == INAPP:  # becomes visible in the bell once marked sent
        return
    if out.channel == WHATSAPP:
        await whatsapp.send_template(out.to, out.params, template=out.template)
    else:
        await mailer.deliver(out.to, out.subject, out.body, reply_to=out.reply_to, from_name=out.from_name)


async def _record(row_id: uuid.UUID, household_id: uuid.UUID, user_id: uuid.UUID, now: datetime,
                  attempts: int, exc: BaseException | None) -> None:
    session = await _scoped(household_id, user_id)
    try:
        row = (await session.execute(select(Notification).where(Notification.id == row_id))).scalar_one_or_none()
        if row is not None:
            if exc is None:
                row.status, row.sent_at, row.last_error = "sent", now, None
            else:
                row.last_error = error_label(exc)
                row.status = "queued" if is_transient(exc) and attempts < MAX_ATTEMPTS else "failed"
        await session.commit()
    finally:
        await session.close()


async def send_due(now: datetime) -> int:
    """Deliver every queued row whose time has come, each at most once; returns how many went out."""
    from app.services import notification_kinds  # noqa: F401 - every kind registered, however this is called

    async with core_db.system_session() as s:
        due = (await s.execute(
            select(Notification.id, Notification.household_id, Notification.user_id, Household.owner_user_id, Household.is_active)
            .join(Household, Household.id == Notification.household_id)
            .where(Notification.status == "queued", Notification.send_at <= now)
            .order_by(rank_order(), Notification.send_at, Notification.id)
            .limit(BATCH)
        )).all()
    sent = 0
    for row_id, household_id, user_id, owner_id, active in due:
        acting = user_id or owner_id
        try:
            claimed = await _claim(row_id, household_id, acting, bool(active), now)
            if claimed is None:
                continue
            out, kind_name, attempts = claimed
            try:
                await _deliver(out)
            except Exception as exc:  # noqa: BLE001 - recorded on the row; the label never holds message text
                log.warning("notification %s (%s) failed: %s", row_id, kind_name, error_label(exc))
                await _record(row_id, household_id, acting, now, attempts, exc)
                continue
            await _record(row_id, household_id, acting, now, attempts, None)
            sent += 1
        except Exception as exc:  # noqa: BLE001 - one row must not stop the rest
            log.warning("notification %s could not be handled: %s", row_id, error_label(exc))
    return sent


async def purge_old(now: datetime) -> int:
    """Delete finished (and unconfirmed) rows older than RETENTION_DAYS; queued rows are kept."""
    cutoff = now - timedelta(days=RETENTION_DAYS)
    async with core_db.system_session() as s:
        households = (await s.execute(
            select(Notification.household_id, Household.owner_user_id)
            .join(Household, Household.id == Notification.household_id)
            .where(Notification.status.in_(PURGED), Notification.created_at < cutoff)
            .distinct()
        )).all()
    gone = 0
    for household_id, owner_id in households:
        session = await _scoped(household_id, owner_id)
        try:
            result = await session.execute(delete(Notification).where(
                Notification.household_id == household_id, Notification.status.in_(PURGED),
                Notification.created_at < cutoff,
            ))
            gone += result.rowcount or 0
            await session.commit()
        finally:
            await session.close()
    return gone


async def forget_person(user_id: uuid.UUID) -> int:
    """An account was deleted: remove the address recorded on every notification to them and cancel the
    ones still queued, in each organisation. Returns how many rows changed."""
    async with core_db.system_session() as s:
        households = (await s.execute(
            select(Notification.household_id, Household.owner_user_id)
            .join(Household, Household.id == Notification.household_id)
            .where(Notification.user_id == user_id).distinct()
        )).all()
    changed = 0
    for household_id, owner_id in households:
        session = await _scoped(household_id, owner_id)
        try:
            mine = (Notification.household_id == household_id, Notification.user_id == user_id)
            await session.execute(update(Notification).where(*mine, Notification.status == "queued").values(status="cancelled"))
            result = await session.execute(update(Notification).where(*mine).values(to_address=None))
            changed += result.rowcount or 0
            await session.commit()
        finally:
            await session.close()
    await _forget_reads(user_id)
    return changed


async def _forget_reads(user_id: uuid.UUID) -> None:
    """Remove which announcements the person read (per person, no organisation: the request session)."""
    from app.api import deps
    from app.models.announcement import AnnouncementRead

    async with deps.SessionFactory() as session, session.begin():
        await session.execute(delete(AnnouncementRead).where(AnnouncementRead.user_id == user_id))


async def run_notifications(now: datetime | None = None) -> int:
    """Queue what is due for every kind, deliver what is due, forget what is old; returns how many went out."""
    from datetime import UTC

    from app.services import notification_kinds  # noqa: F401 - registers the kinds

    from app.services import ops_alert

    now = now or datetime.now(UTC)
    for kind in list(KINDS.values()):
        try:
            queued = await kind.produce(now)
            if queued:
                log.info("notifications queued (%s): %s", kind.name, queued)
        except Exception as exc:  # noqa: BLE001 - one kind must not stop the others
            log.exception("notification producer %s failed", kind.name)
            await ops_alert.job_failed(f"notifications: {kind.name}", exc, now)
    sent = await send_due(now)
    try:
        await purge_old(now)
    except Exception as exc:  # noqa: BLE001
        log.exception("old notifications could not be removed")
        await ops_alert.job_failed("clean-up: notifications", exc, now)
    for kind in list(KINDS.values()):
        if kind.purge is None:
            continue
        try:
            await kind.purge(now)
        except Exception as exc:  # noqa: BLE001 - one kind must not stop the others
            log.exception("old %s records could not be removed", kind.name)
            await ops_alert.job_failed(f"clean-up: {kind.name}", exc, now)
    return sent
