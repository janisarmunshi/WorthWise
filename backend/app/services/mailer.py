"""Outgoing mail, plain text, sent in the background so a request never waits for the mail server.

Uses the standard library's SMTP client in a worker thread. With no ``WW_SMTP_HOST`` set (development,
tests) messages are only logged.
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from app.core.config import settings

log = logging.getLogger(__name__)
_pending: set[asyncio.Task] = set()


def _build(to: str, subject: str, body: str, reply_to: str | None = None, from_name: str | None = None) -> EmailMessage:
    """The message itself: ``From`` carries a display name and ``Reply-To`` is set only when given."""
    sender = settings.smtp_from or settings.smtp_username
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, sender)) if from_name else sender
    msg["To"] = to
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def _deliver(to: str, subject: str, body: str, *, reply_to: str | None = None, from_name: str | None = None) -> None:
    msg = _build(to, subject, body, reply_to, from_name)
    if settings.smtp_use_ssl:
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ssl.create_default_context(), timeout=30) as s:
            if settings.smtp_username:
                s.login(settings.smtp_username, settings.smtp_password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
            s.ehlo()
            if s.has_extn("starttls"):
                s.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                s.login(settings.smtp_username, settings.smtp_password)
            s.send_message(msg)


async def deliver(to: str, subject: str, body: str, *, reply_to: str | None = None, from_name: str | None = None) -> None:
    """Build and send now (in a worker thread) and raise whatever fails, for callers that record the outcome."""
    if not settings.smtp_host:
        log.info("mail not sent (no WW_SMTP_HOST): to=%s subject=%s", to, subject)
        return
    await asyncio.to_thread(_deliver, to, subject, body, reply_to=reply_to, from_name=from_name)


def send(to: str, subject: str, body: str, *, reply_to: str | None = None, from_name: str | None = None) -> None:
    """Queue a message; a failure is logged and never raised."""
    if not settings.smtp_host:
        log.info("mail not sent (no WW_SMTP_HOST): to=%s subject=%s", to, subject)
        return

    async def run() -> None:
        try:
            await asyncio.to_thread(_deliver, to, subject, body, reply_to=reply_to, from_name=from_name)
        except Exception as exc:  # noqa: BLE001
            log.warning("mail to %s failed: %s", to, exc)

    try:
        task = asyncio.get_running_loop().create_task(run())
    except RuntimeError:  # no running loop (scripts): send now
        try:
            _deliver(to, subject, body, reply_to=reply_to, from_name=from_name)
        except Exception as exc:  # noqa: BLE001
            log.warning("mail to %s failed: %s", to, exc)
        return
    _pending.add(task)
    task.add_done_callback(_pending.discard)
