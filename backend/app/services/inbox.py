"""The bell's inbox: one person's in-app alerts in the current organisation, plus CountPanda's announcements.

* Alerts: sent ``inapp`` queue rows to this person in this organisation, from the last ``ALERT_DAYS``; each
  is rendered now by its kind, in the reader's own session, and left out when it no longer applies.
* Announcements: published, not withdrawn, inside their show window (``ANNOUNCEMENT_DAYS`` after
  ``show_from`` when there is no end); promotions are left out once the person switched them off.
* Order: service notices currently showing are pinned first, then everything newest first. The cursor is
  the last item's time and id, opaque to the client; pinned items only head the first page.
* The unread count covers alerts and service notices, never promotions.

Both announcement tables have no row-level security, so every query here filters on the person's own id."""

from __future__ import annotations

import base64
import binascii
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.announcement import Announcement, AnnouncementRead
from app.models.notification import Notification
from app.models.user import AppUser

ALERT_DAYS = 30
ANNOUNCEMENT_DAYS = 90
ALERT_LINK_LABEL = "Open"

Source = Literal["alert", "announcement"]


@dataclass
class Item:
    id: uuid.UUID
    source: Source
    kind: str
    title: str
    body: str
    link_url: str | None
    link_label: str | None
    at: datetime
    read: bool
    pinned: bool

    @property
    def counts(self) -> bool:
        return not self.read and (self.source == "alert" or self.kind == "service")


class BadCursor(ValueError):
    pass


def encode_cursor(item: Item) -> str:
    raw = f"{item.at.isoformat()}|{item.id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        at, ident = base64.urlsafe_b64decode(padded.encode()).decode().split("|")
        when = datetime.fromisoformat(at)
        if when.tzinfo is None:
            raise ValueError
        return when, uuid.UUID(ident)
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise BadCursor("invalid cursor") from exc


async def _announcements(db: AsyncSession, user: AppUser, now: datetime) -> list[Item]:
    query = select(Announcement, AnnouncementRead.read_at).outerjoin(
        AnnouncementRead,
        (AnnouncementRead.announcement_id == Announcement.id) & (AnnouncementRead.user_id == user.id),
    ).where(
        Announcement.withdrawn_at.is_(None),
        Announcement.kind.is_not(None),
        Announcement.show_from <= now,
        or_(Announcement.show_until > now,
            Announcement.show_until.is_(None) & (Announcement.show_from > now - timedelta(days=ANNOUNCEMENT_DAYS))),
    )
    if user.promo_off_at is not None:
        query = query.where(Announcement.kind != "promo")
    items = []
    for ann, read_at in (await db.execute(query)).all():
        items.append(Item(id=ann.id, source="announcement", kind=ann.kind, title=ann.title, body=ann.body,
                          link_url=ann.link_url, link_label=ann.link_label, at=ann.show_from,
                          read=read_at is not None, pinned=ann.kind == "service"))
    return items


async def _alerts(db: AsyncSession, user: AppUser, household_id: uuid.UUID, now: datetime) -> list[Item]:
    from app.services import notification_kinds  # noqa: F401 - every kind registered
    from app.services.notifications import INAPP, KINDS

    rows = (await db.execute(select(Notification).where(
        Notification.household_id == household_id, Notification.user_id == user.id,
        Notification.channel == INAPP, Notification.status == "sent",
        Notification.send_at > now - timedelta(days=ALERT_DAYS),
    ))).scalars().all()
    items = []
    for row in rows:
        kind = KINDS.get(row.kind)
        if kind is None or kind.render_inapp is None:
            continue
        try:  # a bug in one kind hides its item, never the whole list
            async with db.begin_nested():
                shown = await kind.render_inapp(db, row, now)
        except Exception:  # noqa: BLE001
            shown = None
        if shown is None:
            continue
        items.append(Item(id=row.id, source="alert", kind=row.kind, title=shown.title, body=shown.body,
                          link_url=shown.link_path, link_label=ALERT_LINK_LABEL if shown.link_path else None,
                          at=row.send_at, read=row.read_at is not None, pinned=False))
    return items


async def visible(db: AsyncSession, user: AppUser, household_id: uuid.UUID, now: datetime) -> list[Item]:
    """Everything the bell shows right now, in display order."""
    items = await _announcements(db, user, now) + await _alerts(db, user, household_id, now)
    pinned = sorted((i for i in items if i.pinned), key=lambda i: (i.at, i.id), reverse=True)
    rest = sorted((i for i in items if not i.pinned), key=lambda i: (i.at, i.id), reverse=True)
    return pinned + rest


async def page(db: AsyncSession, user: AppUser, household_id: uuid.UUID, now: datetime,
               before: str | None, limit: int) -> tuple[list[Item], str | None]:
    items = await visible(db, user, household_id, now)
    if before is not None:
        at, ident = decode_cursor(before)
        items = [i for i in items if not i.pinned and (i.at, i.id) < (at, ident)]
    chunk = items[:limit]
    more = len(items) > limit
    return chunk, (encode_cursor(chunk[-1]) if more and chunk else None)


async def unread_count(db: AsyncSession, user: AppUser, household_id: uuid.UUID, now: datetime) -> int:
    return sum(1 for i in await visible(db, user, household_id, now) if i.counts)


async def mark_read(db: AsyncSession, user: AppUser, household_id: uuid.UUID, now: datetime,
                    wanted: set[tuple[str, uuid.UUID]] | None) -> None:
    """Mark the given items (or, with None, everything showing) read. Only items the person can see now
    are touched; other people's alerts and unknown ids are ignored."""
    shown = [i for i in await visible(db, user, household_id, now) if not i.read]
    if wanted is not None:
        shown = [i for i in shown if (i.source, i.id) in wanted]
    alert_ids = [i.id for i in shown if i.source == "alert"]
    ann_ids = [i.id for i in shown if i.source == "announcement"]
    if alert_ids:
        await db.execute(update(Notification).where(
            Notification.id.in_(alert_ids), Notification.user_id == user.id,
            Notification.household_id == household_id,
        ).values(read_at=now))
    if ann_ids:
        await db.execute(pg_insert(AnnouncementRead).values(
            [{"user_id": user.id, "announcement_id": a, "read_at": now} for a in ann_ids]
        ).on_conflict_do_nothing())
