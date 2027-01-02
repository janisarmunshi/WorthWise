"""Email the owner when a background job fails, so a job that keeps failing is noticed the same day.

* At most one email per job per UTC day (kept in memory; a restart may send one more).
* The email names the job and the error's type only (``error_label``), never the error's text, which
  can quote a person's name, an address or an amount.
* The address is in the file named by ``WW_OPS_ALERT_TO_FILE`` (the nightly backup's ``alert-to`` on
  the server), never in the code. No address or no mail server: nothing is sent, only logged.
* Never raises: an alert that fails is logged and the job loop carries on.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime
from pathlib import Path

from app.core.config import settings
from app.services import mailer

log = logging.getLogger(__name__)

SUBJECT = "CountPanda: a background job failed"
_tried: dict[str, date] = {}


def reset() -> None:
    _tried.clear()


def _address() -> str:
    try:
        return Path(settings.ops_alert_to_file).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _body(job: str, exc: BaseException, now: datetime) -> str:
    from app.services.notifications import error_label

    return (
        f'The background job "{job}" failed at {now:%H:%M} UTC on {now:%Y-%m-%d}.\n'
        f"Error type: {error_label(exc)}\n\n"
        "The other jobs carry on, and this one tries again on its next run. "
        "You get at most one of these emails a day for each job.\n"
        "Details are in the API log on the server: systemctl status worthwise-api"
    )


async def job_failed(job: str, exc: BaseException, now: datetime | None = None) -> bool:
    """Email the owner about ``job`` unless already tried today; True when an email went out."""
    now = now or datetime.now(UTC)
    today = now.astimezone(UTC).date()
    if _tried.get(job) == today:
        return False
    to = _address()
    if not to or not settings.smtp_host:
        log.warning("job %s failed; no alert sent (no address or no mail server)", job)
        return False
    _tried[job] = today  # once a day, whether or not the mail server takes it
    try:
        await asyncio.to_thread(mailer._deliver, to, SUBJECT, _body(job, exc, now.astimezone(UTC)))
    except Exception as exc2:  # noqa: BLE001 - the alert must never stop the jobs
        log.warning("the alert for job %s could not be sent: %s", job, type(exc2).__name__)
        return False
    return True
