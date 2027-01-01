"""Subscription alerts (kind ``subscription_due``): the day before a subscription is charged, at 09:00 in
each person's own time zone, its creator and its assignee are told by email and, when they agreed,
WhatsApp.

Who may be told is checked again when the message goes: a subscription that was paused, ended, changed
to another kind or moved to another date, or a person who can no longer see it (permission to make
entries and access to its project) or switched the alert off, is not told. Account names never appear:
accounts can be private.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core import db as core_db
from app.core.config import settings
from app.models.enums import MemberStatus
from app.models.household import Household, HouseholdMember
from app.models.project import Project
from app.models.recurring_entry import RecurringEntry
from app.models.user import AppUser
from app.services.entry_people import can_see_entry
from app.services.lending_reminders import clean_name, fmt_date, fmt_money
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
from app.services.reminders import entry_amount
from app.services.todo_alerts import FOOTER, SEND_HOUR, local_now, one_line

KIND = "subscription_due"
SUBSCRIPTION = "subscription"


def dedupe_key(entry_id, next_due: date, user_id, channel: str) -> str:
    return f"subscription_due:{entry_id}:{next_due.isoformat()}:{user_id}:{channel}"


def is_alert_time(local: datetime, charge_on: date) -> bool:
    return local.date() == charge_on - timedelta(days=1) and local.hour >= SEND_HOUR


def channels_for(user: AppUser) -> list[str]:
    out = []
    if user.email and user.subscription_alert_email:
        out.append(EMAIL)
    if user.email and user.subscription_alert_inapp:  # no email left means an erased account
        out.append(INAPP)
    if (whatsapp_ready(KIND) and user.whatsapp_number and user.whatsapp_opt_in_at is not None
            and user.subscription_alert_whatsapp):
        out.append(WHATSAPP)
    return out


def amount_text(entry: RecurringEntry) -> str | None:
    """What the Subscriptions screen shows: the debit lines' total, or nothing when it isn't fixed."""
    amount = entry_amount(entry.lines)
    return fmt_money(amount, entry.currency) if amount is not None else None


def render_email(name: str, title: str, amount: str | None, charge_on: date, project: str, org: str) -> tuple[str, str]:
    title = one_line(title)
    base = settings.frontend_base_url
    lines = [f"Hello {name},", "", title]
    if amount is not None:
        lines.append(f"Amount: {amount}")
    lines += [
        f"Charged on: {fmt_date(charge_on)}",
        f"Project: {project}",
        f"Organisation: {org}",
        "",
        f"See your subscriptions: {base}/recurring",
        "",
        "--",
        FOOTER,
        f"Change these alerts in your Profile: {base}/profile",
    ]
    return f"Subscription charged tomorrow: {title}", "\n".join(lines)


def _wanted(entry: RecurringEntry, live: set[uuid.UUID]) -> bool:
    return entry.kind == SUBSCRIPTION and entry.active and entry.next_due is not None and entry.project_id in live


async def produce(now: datetime) -> int:
    """Queue the alerts whose moment has come (09:00 local on the day before the charge); nothing is sent here."""
    from app.services.nominees import scoped_session
    from app.services.todo_access import live_project_ids

    today = now.astimezone(UTC).date()
    plan: dict[uuid.UUID, list[dict]] = {}
    owners: dict[uuid.UUID, uuid.UUID] = {}
    async with core_db.system_session() as s:
        rows = (await s.execute(
            select(RecurringEntry, Household.owner_user_id)
            .join(Household, Household.id == RecurringEntry.household_id)
            .where(RecurringEntry.kind == SUBSCRIPTION, RecurringEntry.active.is_(True),
                   RecurringEntry.next_due >= today - timedelta(days=1), RecurringEntry.next_due <= today + timedelta(days=2),
                   Household.is_active.is_(True))
        )).all()
        people: dict[uuid.UUID, dict[uuid.UUID, tuple[HouseholdMember, AppUser]]] = {}
        lives: dict[uuid.UUID, set[uuid.UUID]] = {}
        for entry, owner in rows:
            hh = entry.household_id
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
            if not _wanted(entry, lives[hh]):
                continue
            for uid in {entry.created_by, entry.assignee_id} - {None}:
                pair = people[hh].get(uid)
                if pair is None:
                    continue
                member, user = pair
                if not is_alert_time(local_now(now, user.time_zone), entry.next_due):
                    continue
                if not can_see_entry(s, user, member, entry.project_id):
                    continue
                for channel in channels_for(user):
                    plan.setdefault(hh, []).append(dict(
                        household_id=hh, kind=KIND, subject_id=entry.id, channel=channel, user_id=uid,
                        dedupe_key=dedupe_key(entry.id, entry.next_due, uid, channel),
                        send_at=now, for_date=entry.next_due,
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


async def _current(session, row, *, lock: bool):
    """``(entry, user)`` while the alert still applies to its person, else None: the subscription is live and
    still due on that date, and they still made it or have it and can still see its project."""
    from app.services.todo_access import live_project_ids

    query = select(RecurringEntry).where(RecurringEntry.id == row.subject_id)
    entry = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if entry is None or not _wanted(entry, await live_project_ids(session, row.household_id)):
        return None
    if entry.next_due != row.for_date:
        return None
    uid = row.user_id
    if uid is None or uid not in (entry.created_by, entry.assignee_id):
        return None
    member = (await session.execute(
        select(HouseholdMember).where(HouseholdMember.household_id == row.household_id, HouseholdMember.user_id == uid,
                                      HouseholdMember.status == MemberStatus.active)
        .options(selectinload(HouseholdMember.project_access))
    )).scalar_one_or_none()
    user = (await session.execute(select(AppUser).where(AppUser.id == uid))).scalar_one_or_none()
    if member is None or user is None or not can_see_entry(session, user, member, entry.project_id):
        return None
    return entry, user


async def render_inapp(session, row, now: datetime) -> InAppItem | None:
    """The bell's text, read in the reader's own session; None once paid, moved on or out of their sight."""
    current = await _current(session, row, lock=False)
    if current is None:
        return None
    entry, _user = current
    return InAppItem(title=f"{one_line(entry.name)} due {fmt_date(entry.next_due)}",
                     body=amount_text(entry) or "Amount not set", link_path="/recurring")


async def prepare(session, row, now: datetime) -> Outgoing | None:
    """The alert as it should go now, or None when it is no longer wanted."""
    current = await _current(session, row, lock=True)
    if current is None:
        return None
    entry, user = current
    if local_now(now, user.time_zone).date() >= entry.next_due:
        return None
    if row.channel not in channels_for(user):
        return None
    org = (await session.execute(select(Household.name).where(Household.id == row.household_id))).scalar_one_or_none() or ""
    project = (await session.execute(select(Project.name).where(Project.id == entry.project_id))).scalar_one_or_none() or ""
    name = clean_name(user.display_name, "there")
    amount = amount_text(entry)
    if row.channel == WHATSAPP:
        return Outgoing(WHATSAPP, user.whatsapp_number,
                        params=[name, one_line(entry.name), amount or "not set", fmt_date(entry.next_due), one_line(org)],
                        template=whatsapp_template_for(KIND))
    subject, body = render_email(name, entry.name, amount, entry.next_due, one_line(project), one_line(org))
    if row.channel == INAPP:
        return Outgoing(INAPP, None, subject, body)
    return Outgoing(EMAIL, user.email, subject, body, from_name="CountPanda")
