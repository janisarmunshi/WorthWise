"""The email wording for reminders to people who owe the account holder money.

Plain text only. The owner can change the subject and body of each level, but the stop link and the
footer are added here after the owner's text and can never be removed. Anything link-like in the
owner's text (or in a value put into it) is taken out.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, fields

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.debtor import DebtReminderSettings
from app.services.debt_schedule import DEFAULT_LEVELS, Level
from app.services.lending_reminders import _URLISH

PLACEHOLDERS = ("name", "amount owed", "oldest date", "days late", "due date", "interest rate", "your name")
_TOKEN = re.compile(r"\{(" + "|".join(re.escape(p) for p in PLACEHOLDERS) + r")\}")

DEFAULT_WORDING: dict[int, tuple[str, str]] = {
    0: (
        "A friendly heads-up from {your name}",
        "Hello {name},\n\n"
        "This is a gentle reminder that {amount owed} is due on {due date}.\n\n"
        "If you have already paid, thank you, and please ignore this message.\n\n"
        "Kind regards,\n{your name}",
    ),
    1: (
        "A reminder from {your name}",
        "Hello {name},\n\n"
        "We have not yet received {amount owed}, which has been outstanding since {oldest date}.\n\n"
        "If you have already paid, thank you, and please ignore this message. "
        "If not, please arrange payment when you can.\n\n"
        "Kind regards,\n{your name}",
    ),
    2: (
        "Payment still outstanding: {amount owed}",
        "Hello {name},\n\n"
        "{amount owed} is now {days late} days overdue, outstanding since {oldest date}.\n\n"
        "Please arrange payment as soon as you can. If something is stopping you, "
        "please get in touch with me so we can sort it out.\n\n"
        "Kind regards,\n{your name}",
    ),
    3: (
        "Final reminder: {amount owed} is overdue",
        "Hello {name},\n\n"
        "This is a final reminder. {amount owed} is {days late} days overdue, "
        "outstanding since {oldest date}.\n\n"
        "Please pay it now, or contact me today to agree on how it will be settled.\n\n"
        "Kind regards,\n{your name}",
    ),
}


@dataclass(frozen=True)
class Values:
    name: str
    amount_owed: str
    oldest_date: str
    days_late: str
    due_date: str
    interest_rate: str
    your_name: str


def _fill(text: str, values: dict[str, str]) -> str:
    return _TOKEN.sub(lambda m: values[m.group(1)], text)


def render(subject: str, body: str, values: Values) -> tuple[str, str]:
    """Fill the placeholders; drop lines left empty; remove link-like text. Unknown {...} stays."""
    vals = {p: getattr(values, f.name) or "" for p, f in zip(PLACEHOLDERS, fields(values), strict=True)}

    out_subject = " ".join(_URLISH.sub("", _fill(subject, vals)).split())

    lines: list[str] = []
    for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        filled = _URLISH.sub("", _fill(line, vals))
        filled = re.sub(r"(?<=\S) {2,}", " ", filled).rstrip()
        if line.strip() and not filled.strip():
            continue  # a line that held only text that is now empty
        if not line.strip() and lines and not lines[-1]:
            continue  # never more than one blank line in a row
        lines.append(filled)
    return out_subject, "\n".join(lines).strip()


def email_text(subject: str, body: str, footer: str, stop_link: str) -> tuple[str, str]:
    """The subject and the body with the stop link and the footer always at the end."""
    return subject, f"{body}\n\n--\nStop these reminders: {stop_link}\n{footer}"


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def effective_levels(stored: list | None) -> list[dict]:
    """Four dicts {number, start_days, every_days, max_count, subject, body, is_default_wording}."""
    stored = stored if isinstance(stored, list) else []
    result = []
    for lv in DEFAULT_LEVELS:
        item = stored[lv.number] if lv.number < len(stored) and isinstance(stored[lv.number], dict) else {}
        d_subject, d_body = DEFAULT_WORDING[lv.number]
        subject, body = _text(item.get("subject")), _text(item.get("body"))
        result.append({
            "number": lv.number,
            "start_days": item["start_days"] if item.get("start_days") is not None else lv.start_days,
            "every_days": item["every_days"] if item.get("every_days") is not None else lv.every_days,
            "max_count": item["max_count"] if item.get("max_count") is not None else lv.max_count,
            "subject": subject or d_subject,
            "body": body or d_body,
            "is_default_wording": subject is None and body is None,
        })
    return result


async def load_settings(
    session: AsyncSession, household_id: uuid.UUID
) -> tuple[tuple[Level, ...], bool, dict[int, tuple[str, str]]]:
    row = (
        await session.execute(
            select(DebtReminderSettings).where(DebtReminderSettings.household_id == household_id)
        )
    ).scalar_one_or_none()
    items = effective_levels(row.levels if row else None)
    levels = tuple(Level(i["number"], i["start_days"], i["every_days"], i["max_count"]) for i in items)
    wording = {i["number"]: (i["subject"], i["body"]) for i in items}
    return levels, (row.heads_up if row else True), wording
