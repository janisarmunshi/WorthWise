"""Storing general messages sent from the authYantra console (``announcement.*`` webhook events).

Everything is checked again here, whatever the console checked: the kind, the lengths, the dates and,
above all, that a link is ``https://`` on exactly ``countpanda.com`` (no other host, port or user
part), so a compromised console account cannot send people to a lookalike site.

Delivery is at least once and may arrive out of order: a publish repeated changes nothing; a
withdrawal sticks, and one that arrives first leaves a placeholder a later publish cannot undo."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.announcement import KINDS, Announcement

ALLOWED_LINK_HOST = "countpanda.com"
TITLE_MAX = 80
BODY_MAX = 500
LABEL_MAX = 30


def _text(data: dict[str, Any], key: str, limit: int, *, required: bool) -> str | None:
    value = data.get(key)
    if value is None or value == "":
        if required:
            raise ValueError(f"{key} required")
        return None
    if not isinstance(value, str) or len(value) > limit or not value.strip():
        raise ValueError(f"invalid {key}")
    return value


def _when(data: dict[str, Any], key: str, *, required: bool) -> datetime | None:
    value = data.get(key)
    if value is None:
        if required:
            raise ValueError(f"{key} required")
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"invalid {key}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{key} needs a time zone")
    return parsed


def parse_id(value: Any) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid id") from exc


def link_allowed(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and parts.hostname == ALLOWED_LINK_HOST and port is None
            and parts.username is None and parts.password is None
            and parts.netloc == ALLOWED_LINK_HOST)


def validate_published(data: dict[str, Any]) -> dict[str, Any]:
    """The row's values from an ``announcement.published`` payload; ``ValueError`` when anything is off."""
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError("invalid kind")
    link_url = _text(data, "link_url", 500, required=False)
    link_label = _text(data, "link_label", LABEL_MAX, required=link_url is not None)
    if link_url is None and link_label is not None:
        raise ValueError("link_label without link_url")
    if link_url is not None and not link_allowed(link_url):
        raise ValueError("link must be https on countpanda.com")
    show_from = _when(data, "show_from", required=True)
    show_until = _when(data, "show_until", required=False)
    if show_until is not None and show_until <= show_from:
        raise ValueError("show_until must be after show_from")
    return {
        "id": parse_id(data.get("id")),
        "kind": kind,
        "title": _text(data, "title", TITLE_MAX, required=True),
        "body": _text(data, "body", BODY_MAX, required=True),
        "link_url": link_url,
        "link_label": link_label,
        "show_from": show_from,
        "show_until": show_until,
        "published_at": _when(data, "published_at", required=False) or show_from,
    }


async def store_published(session: AsyncSession, values: dict[str, Any]) -> None:
    """Insert or refresh the message; an existing withdrawal is never cleared."""
    content = {k: v for k, v in values.items() if k != "id"}
    stmt = pg_insert(Announcement).values(**values)
    stmt = stmt.on_conflict_do_update(index_elements=[Announcement.id], set_=content)
    await session.execute(stmt)


async def store_withdrawn(session: AsyncSession, announcement_id: uuid.UUID, withdrawn_at: datetime) -> None:
    """Mark it withdrawn, keeping the earliest withdrawal; unknown ids get a content-free placeholder."""
    stmt = pg_insert(Announcement).values(id=announcement_id, withdrawn_at=withdrawn_at)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Announcement.id],
        set_={"withdrawn_at": func.coalesce(Announcement.withdrawn_at, stmt.excluded.withdrawn_at)},
    )
    await session.execute(stmt)
