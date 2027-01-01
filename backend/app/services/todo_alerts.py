"""To-do alerts (kind ``todo_due``): the day before a to-do's date, at 09:00 in each person's own time
zone, its creator and its assignee are told by email and, when they agreed, WhatsApp.

A month to-do is stored as its 1st, so "the day before" is the last day of the month before. Who may
be told is checked again when the message goes: a to-do that is done, deleted, re-dated or
re-assigned, or a person who can no longer see it or switched the alert off, is not told. Notes are
never put in a message.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core import db as core_db
from app.core.config import settings
from app.models.enums import MemberStatus
from app.models.household import Household, HouseholdMember
from app.models.notification import Notification
from app.models.project import Project
from app.models.todo import Todo, TodoFolder
from app.models.user import AppUser
from app.services.lending_reminders import MONTHS, clean_name, fmt_date
from app.services.notifications import (
    EMAIL,
    INAPP,
    WHATSAPP,
    InAppItem,
    Outgoing,
    queue,
    whatsapp_ready,
    whatsapp_template_for,
)

log = logging.getLogger(__name__)

KIND = "todo_due"
SEND_HOUR = 9
FOOTER = "Automated message from countpanda.com"


def alert_day(due_on: date) -> date:
    return due_on - timedelta(days=1)


def dedupe_key(todo_id, due_on: date, is_month: bool, user_id, channel: str) -> str:
    return f"todo_due:{todo_id}:{due_on.isoformat()}:{'m' if is_month else 'd'}:{user_id}:{channel}"


def stage_of(is_month: bool) -> str:
    return "month" if is_month else "day"


def local_now(now: datetime, tz: str | None) -> datetime:
    """``now`` in the person's zone; a missing or unknown zone counts as UTC."""
    try:
        return now.astimezone(ZoneInfo(tz)) if tz else now.astimezone(UTC)
    except (ZoneInfoNotFoundError, ValueError, OSError):  # OSError: a folder of zones such as "America"
        return now.astimezone(UTC)


def is_alert_time(local: datetime, due_on: date) -> bool:
    return local.date() == alert_day(due_on) and local.hour >= SEND_HOUR


def channels_for(user: AppUser) -> list[str]:
    out = []
    if user.email and user.todo_alert_email:
        out.append(EMAIL)
    if user.email and user.todo_alert_inapp:  # no email left means an erased account: nothing at all
        out.append(INAPP)
    if whatsapp_ready(KIND) and user.whatsapp_number and user.whatsapp_opt_in_at is not None and user.todo_alert_whatsapp:
        out.append(WHATSAPP)
    return out


def one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def date_text(due_on: date, is_month: bool) -> str:
    return f"{MONTHS[due_on.month - 1]} {due_on.year}" if is_month else fmt_date(due_on)


def render_email(name: str, title: str, due_on: date, is_month: bool, where: str, org: str) -> tuple[str, str]:
    title = one_line(title)
    subject = f"To-do due {'next month' if is_month else 'tomorrow'}: {title}"
    base = settings.frontend_base_url
    body = "\n".join([
        f"Hello {name},",
        "",
        title,
        f"Due: {date_text(due_on, is_month)}",
        f"Folder: {where}",
        f"Organisation: {org}",
        "",
        f"Open your to-dos: {base}/todos",
        "",
        "--",
        FOOTER,
        f"Change these alerts in your Profile: {base}/profile",
    ])
    return subject, body


def _member_ctx(session, user: AppUser, member: HouseholdMember):
    from app.services.reminders import member_context

    return member_context(session, user, member)


def _sees(session, user: AppUser, member: HouseholdMember, folder: TodoFolder, live: set[uuid.UUID]) -> bool:
    from app.services.todo_access import sees

    return sees(_member_ctx(session, user, member), folder, live)


async def produce(now: datetime) -> int:
    """Queue the alerts whose moment has come (09:00 local on the day before); nothing is sent here."""
    from app.services.nominees import scoped_session
    from app.services.todo_access import live_project_ids

    today = now.astimezone(UTC).date()
    plan: dict[uuid.UUID, list[dict]] = {}
    owners: dict[uuid.UUID, uuid.UUID] = {}
    async with core_db.system_session() as s:
        rows = (await s.execute(
            select(Todo, TodoFolder, Household.owner_user_id)
            .join(TodoFolder, TodoFolder.id == Todo.folder_id)
            .join(Household, Household.id == Todo.household_id)
            .where(Todo.done_at.is_(None), Todo.due_on.is_not(None),
                   Todo.due_on >= today - timedelta(days=1), Todo.due_on <= today + timedelta(days=2),
                   Household.is_active.is_(True))
        )).all()
        people: dict[uuid.UUID, dict[uuid.UUID, tuple[HouseholdMember, AppUser]]] = {}
        lives: dict[uuid.UUID, set[uuid.UUID]] = {}
        for todo, folder, owner in rows:
            hh = todo.household_id
            owners[hh] = owner
            if hh not in people:
                people[hh] = {
                    m.user_id: (m, u) for m, u in (await s.execute(
                        select(HouseholdMember, AppUser).join(AppUser, AppUser.id == HouseholdMember.user_id)
                        .where(HouseholdMember.household_id == hh, HouseholdMember.status == MemberStatus.active)
                        .options(selectinload(HouseholdMember.project_access))
                    )).all()
                }
                lives[hh] = await live_project_ids(s, hh)
            for uid in {todo.created_by, todo.assignee_id} - {None}:
                pair = people[hh].get(uid)
                if pair is None:
                    continue
                member, user = pair
                if not is_alert_time(local_now(now, user.time_zone), todo.due_on):
                    continue
                if not _sees(s, user, member, folder, lives[hh]):
                    continue
                for channel in channels_for(user):
                    plan.setdefault(hh, []).append(dict(
                        household_id=hh, kind=KIND, subject_id=todo.id, channel=channel, user_id=uid,
                        dedupe_key=dedupe_key(todo.id, todo.due_on, todo.due_is_month, uid, channel),
                        send_at=now, for_date=todo.due_on, stage=stage_of(todo.due_is_month),
                    ))
    added = 0
    for hh, items in plan.items():
        session = await scoped_session(hh, owners[hh])
        try:
            for item in items:
                added += await queue(session, **item)
            await session.commit()
        finally:
            await session.close()
    return added


async def _current(session, row: Notification, *, lock: bool):
    """``(todo, folder, user, live)`` while the alert still applies to its person, else None: the to-do is
    open and unchanged, and they still made it or have it and can still see its folder."""
    from app.services.todo_access import live_project_ids

    query = select(Todo).where(Todo.id == row.subject_id)
    todo = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if todo is None or todo.done_at is not None or todo.due_on is None:
        return None
    if todo.due_on != row.for_date or stage_of(todo.due_is_month) != row.stage:
        return None
    uid = row.user_id
    if uid is None or uid not in (todo.created_by, todo.assignee_id):
        return None
    member = (await session.execute(
        select(HouseholdMember).where(HouseholdMember.household_id == row.household_id, HouseholdMember.user_id == uid,
                                      HouseholdMember.status == MemberStatus.active)
        .options(selectinload(HouseholdMember.project_access))
    )).scalar_one_or_none()
    user = (await session.execute(select(AppUser).where(AppUser.id == uid))).scalar_one_or_none()
    folder = (await session.execute(select(TodoFolder).where(TodoFolder.id == todo.folder_id))).scalar_one_or_none()
    if member is None or user is None or folder is None:
        return None
    live = await live_project_ids(session, row.household_id)
    if not _sees(session, user, member, folder, live):
        return None
    return todo, folder, user, live


async def _where(session, folder: TodoFolder, live: set[uuid.UUID]) -> str:
    from app.services.todo_access import is_only_me

    if is_only_me(folder, live):
        return f"{folder.name} (Only me)"
    project = (await session.execute(select(Project.name).where(Project.id == folder.project_id))).scalar_one_or_none() or ""
    return f"{folder.name} ({project})"


async def render_inapp(session, row: Notification, now: datetime) -> InAppItem | None:
    """The bell's text, read in the reader's own session; None once it no longer applies to them. It stays
    after the date has passed (the bell ages items out on its own)."""
    current = await _current(session, row, lock=False)
    if current is None:
        return None
    todo, folder, _user, live = current
    return InAppItem(title=f"To-do due {date_text(todo.due_on, todo.due_is_month)}",
                     body=f"{one_line(todo.title)} · {await _where(session, folder, live)}", link_path="/todos")


async def prepare(session, row: Notification, now: datetime) -> Outgoing | None:
    """The alert as it should go now, or None when it is no longer wanted."""
    current = await _current(session, row, lock=True)
    if current is None:
        return None
    todo, folder, user, live = current
    if local_now(now, user.time_zone).date() >= todo.due_on:
        return None
    if row.channel not in channels_for(user):
        return None
    org = (await session.execute(select(Household.name).where(Household.id == row.household_id))).scalar_one_or_none() or ""
    where = await _where(session, folder, live)
    name = clean_name(user.display_name, "there")
    if row.channel == WHATSAPP:
        return Outgoing(WHATSAPP, user.whatsapp_number,
                        params=[name, one_line(todo.title), date_text(todo.due_on, todo.due_is_month), one_line(org)],
                        template=whatsapp_template_for(KIND))
    subject, body = render_email(name, todo.title, todo.due_on, todo.due_is_month, where, one_line(org))
    if row.channel == INAPP:
        return Outgoing(INAPP, None, subject, body)
    return Outgoing(EMAIL, user.email, subject, body, from_name="CountPanda")
