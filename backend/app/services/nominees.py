"""Nominee access: who an owner named, the waiting periods, and the emails that go with them.

Owners work inside their own organization (row-level security does the scoping). A nominee works from
their own account, so their actions read the nomination on the read-only system connection and write it
in a session scoped to the owner's organization.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core import db as core_db
from app.core.config import settings
from app.models.household import Household, HouseholdMember
from app.models.nominee import Nominee, NomineeProject
from app.models.project import Project
from app.models.user import AppUser
from app.services import mailer


def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, token_hash(raw)


def accept_link(raw: str) -> str:
    return f"{settings.frontend_base_url}/nominee?token={raw}"


async def owner_emails(household_id: uuid.UUID) -> list[str]:
    async with core_db.system_session() as session:
        return await _owner_emails(session, household_id)


async def _owner_emails(session, household_id: uuid.UUID) -> list[str]:
    rows = (
        await session.execute(
            select(AppUser.email)
            .join(HouseholdMember, HouseholdMember.user_id == AppUser.id)
            .where(HouseholdMember.household_id == household_id, HouseholdMember.org_role == "owner")
        )
    ).scalars()
    return [e for e in rows if e]


async def household_info(household_id: uuid.UUID) -> tuple[str, uuid.UUID | None]:
    """The organization's name and authYantra id (read on the system connection: nominees are not members)."""
    async with core_db.system_session() as s:
        row = (await s.execute(select(Household.name, Household.auth_org_id).where(Household.id == household_id))).first()
    return (row[0] or "a CountPanda organization", row[1]) if row else ("a CountPanda organization", None)


async def household_name(household_id: uuid.UUID) -> str:
    return (await household_info(household_id))[0]


async def _person_name(user_id: uuid.UUID | None) -> str:
    """How to name the owner who made a nomination in an email to the nominee."""
    if user_id is not None:
        async with core_db.system_session() as s:
            row = (await s.execute(select(AppUser.display_name, AppUser.email).where(AppUser.id == user_id))).first()
        if row and (row[0] or row[1]):
            return row[0] or row[1]
    return "The owner"


async def scoped_session(household_id: uuid.UUID, user_id: uuid.UUID):
    """A writable session limited to one organization (the request session factory, so tests can swap it)."""
    from app.api import deps  # local import: deps imports this package's models

    session = deps.SessionFactory()
    await session.begin()
    await core_db.set_rls_context(session, household_id=str(household_id), user_id=str(user_id))
    return session


# --- emails ----------------------------------------------------------------------------------

NOT_A_WILL = (
    "Being a nominee here only lets you see the records. It is not a will and gives no right to "
    "any money or property, which pass under the law and the person's will or bank nominations."
)

def scope_label(all_projects: bool, names: list[str]) -> str:
    if all_projects:
        return "all projects"
    return ", ".join(names) if names else "no projects"


async def project_names(session, n: Nominee) -> list[str]:
    """Names of the live projects a nominee is limited to (empty when they get all projects)."""
    if n.all_projects:
        return []
    return list(
        (
            await session.execute(
                select(Project.name)
                .join(NomineeProject, NomineeProject.project_id == Project.id)
                .where(NomineeProject.nominee_id == n.id, Project.deleted_at.is_(None))
                .order_by(Project.name)
            )
        ).scalars()
    )


def mail_nomination(
    email: str, org: str, owner: str, raw: str, wait_days: int, scope: str, away_days: int | None = None
) -> None:
    away = (
        f"{owner} chose to have you told only if CountPanda did not see them for {away_days} days. "
        "That time has passed, so we are telling you now.\n\n"
        if away_days else ""
    )
    mailer.send(email, f"You have been named a nominee for {org} on CountPanda", (
        f"{owner} has named you their nominee for {scope} of {org} on CountPanda.\n\n"
        f"{away}"
        f"If something happens to them, you can ask for read-only access to {scope}, "
        "including the vault items there. "
        f"They are told when you ask, and access opens after {wait_days} day(s) unless they refuse.\n\n"
        f"Accept the nomination here (you can create a free account if you do not have one):\n{accept_link(raw)}\n\n"
        f"{NOT_A_WILL}\n\n"
        "If you did not expect this, you can ignore this email."
    ))


def mail_request_to_owner(email: str, org: str, nominee: str, opens_at: datetime, by: str, scope: str) -> None:
    why = (f"{nominee} has asked for access" if by == "request"
           else "CountPanda has not seen you for a while, so your nominee's access will open")
    mailer.send(email, f"Nominee access to {org} opens on {opens_at:%d %b %Y}", (
        f"{why} to {org}.\n\n"
        f"Unless you refuse, {nominee} will get read-only access to {scope} of {org}, including the "
        f"vault items there, on {opens_at:%d %b %Y %H:%M} UTC.\n\n"
        f"To refuse, sign in to CountPanda and open Profile, Nominees:\n{settings.frontend_base_url}/profile\n"
        + ("\nSigning in also tells CountPanda you are active." if by == "inactivity" else "")
    ))


def mail_opened(email: str, org: str, scope: str) -> None:
    mailer.send(email, f"Your nominee access to {org} is open", (
        f"Your read-only access to {scope} of {org} on CountPanda is now open.\n\n"
        f"Sign in and open Profile to view it:\n{settings.frontend_base_url}/profile"
    ))


def mail_opened_to_owner(email: str, org: str, nominee: str, scope: str) -> None:
    mailer.send(email, f"Nominee access to {org} is now open", (
        f"{nominee} now has read-only access to {scope} of {org} on CountPanda, including the vault "
        "items there.\n\n"
        "To close it, sign in to CountPanda and open Profile, Nominees:\n"
        f"{settings.frontend_base_url}/profile"
    ))


def mail_told_to_owner(email: str, org: str, nominee: str, away_days: int) -> None:
    mailer.send(email, f"Your nominee for {org} has been told", (
        f"CountPanda has not seen you for {away_days} days, so we emailed {nominee} that you named them your "
        f"nominee for {org}, as you asked.\n\n"
        "They can now accept and ask for access. You are emailed when they ask, and you can refuse in "
        f"Profile, Nominees:\n{settings.frontend_base_url}/profile"
    ))


def mail_projects_changed(email: str, org: str, scope: str) -> None:
    mailer.send(email, f"What you can see as nominee for {org} has changed", (
        f"The owner of {org} changed what you could see as their nominee on CountPanda. "
        f"If you are given access, it now covers {scope} of {org}.\n\n"
        f"Your nomination is otherwise unchanged. You can see it in Profile:\n{settings.frontend_base_url}/profile"
    ))


def mail_refused(email: str, org: str) -> None:
    mailer.send(email, f"Your request for access to {org} was refused", (
        f"The owner of {org} refused your request for nominee access on CountPanda. "
        "Your nomination stays in place; you can ask again later."
    ))


# --- the nominee's side ------------------------------------------------------------------------

async def mine(user_id: uuid.UUID) -> list[tuple[Nominee, str, uuid.UUID, list[str]]]:
    async with core_db.system_session() as s:
        rows = (
            await s.execute(
                select(Nominee, Household.name, Household.auth_org_id)
                .join(Household, Household.id == Nominee.household_id)
                .where(Nominee.nominee_user_id == user_id, Household.is_active.is_(True))
                .order_by(Household.name)
            )
        ).all()
        # every chosen project name in one query, not one per nomination
        chosen = [n.id for n, _name, _org in rows if not n.all_projects]
        names: dict[uuid.UUID, list[str]] = {i: [] for i in chosen}
        if chosen:
            for nominee_id, pname in (
                await s.execute(
                    select(NomineeProject.nominee_id, Project.name)
                    .join(Project, NomineeProject.project_id == Project.id)
                    .where(NomineeProject.nominee_id.in_(chosen), Project.deleted_at.is_(None))
                    .order_by(Project.name)
                )
            ).all():
                names[nominee_id].append(pname)
        return [(n, name, org_id, names.get(n.id, [])) for n, name, org_id in rows]


async def find_by_token(raw: str) -> Nominee | None:
    async with core_db.system_session() as s:
        return (await s.execute(select(Nominee).where(Nominee.token_hash == token_hash(raw)))).scalar_one_or_none()


async def find_mine(nominee_id: uuid.UUID, user_id: uuid.UUID) -> Nominee | None:
    async with core_db.system_session() as s:
        return (
            await s.execute(select(Nominee).where(Nominee.id == nominee_id, Nominee.nominee_user_id == user_id))
        ).scalar_one_or_none()


# --- the timer ---------------------------------------------------------------------------------

async def run_due(now: datetime | None = None) -> int:
    """Open access whose waiting period ended; start or cancel inactivity waits. Returns rows changed."""
    now = now or datetime.now(UTC)
    changed = 0
    async with core_db.system_session() as s:
        due = (await s.execute(select(Nominee).where(Nominee.status == "requested", Nominee.opens_at <= now))).scalars().all()
        watch = (
            await s.execute(
                select(Nominee).where(
                    Nominee.inactivity_days.is_not(None),
                    Nominee.status.in_(("ready", "requested"))
                    | ((Nominee.status == "invited") & Nominee.notified_at.is_(None)),
                )
            )
        ).scalars().all()
        last_seen: dict[uuid.UUID, datetime | None] = {}
        for n in watch:
            if n.household_id not in last_seen:
                last_seen[n.household_id] = (
                    await s.execute(
                        select(AppUser.last_seen_at)
                        .join(HouseholdMember, HouseholdMember.user_id == AppUser.id)
                        .where(HouseholdMember.household_id == n.household_id, HouseholdMember.org_role == "owner")
                        .order_by(AppUser.last_seen_at.desc().nulls_last())
                        .limit(1)
                    )
                ).scalar_one_or_none()

    for n in due:
        session = await scoped_session(n.household_id, n.created_by or n.nominee_user_id or uuid.uuid4())
        try:
            row = await session.get(Nominee, n.id)
            # an owner visit since an inactivity wait started cancels it, even at the last minute
            seen = last_seen.get(n.household_id)
            if row and row.status == "requested" and row.requested_by == "inactivity" and seen and row.requested_at and seen > row.requested_at:
                row.status, row.opens_at, row.requested_at, row.requested_by = "ready", None, None, None
            elif row and row.status == "requested":
                row.status, row.opened_at = "open", now
                org = await household_name(row.household_id)
                scope = scope_label(row.all_projects, await project_names(session, row))
                mail_opened(row.email, org, scope)
                for email in await owner_emails(row.household_id):
                    mail_opened_to_owner(email, org, row.email, scope)
            await session.commit()
            changed += 1
        finally:
            await session.close()

    for n in watch:
        seen = last_seen.get(n.household_id)
        session = await scoped_session(n.household_id, n.created_by or n.nominee_user_id or uuid.uuid4())
        try:
            row = await session.get(Nominee, n.id)
            if row is None:
                continue
            if row.status == "requested" and row.requested_by == "inactivity":
                if seen and row.requested_at and seen > row.requested_at:
                    row.status, row.opens_at, row.requested_at, row.requested_by = "ready", None, None, None
                    changed += 1
            elif row.status == "invited" and row.notified_at is None and row.inactivity_days:
                # the owner chose not to tell this nominee; tell them once the owner has been away long enough
                quiet_since = seen or row.created_at
                if quiet_since < now - timedelta(days=row.inactivity_days):
                    raw, row.token_hash = new_token()
                    row.notified_at = now
                    org = await household_name(row.household_id)
                    scope = scope_label(row.all_projects, await project_names(session, row))
                    owner = await _person_name(row.created_by)
                    mail_nomination(row.email, org, owner, raw, row.wait_days, scope, away_days=row.inactivity_days)
                    for email in await owner_emails(row.household_id):
                        mail_told_to_owner(email, org, row.email, row.inactivity_days)
                    changed += 1
            elif row.status == "ready" and row.nominee_user_id and row.inactivity_days:
                quiet_since = seen or row.created_at
                if quiet_since < now - timedelta(days=row.inactivity_days):
                    row.status, row.requested_by, row.requested_at = "requested", "inactivity", now
                    row.opens_at = now + timedelta(days=row.wait_days)
                    org = await household_name(row.household_id)
                    scope = scope_label(row.all_projects, await project_names(session, row))
                    for email in await owner_emails(row.household_id):
                        mail_request_to_owner(email, org, row.email, row.opens_at, "inactivity", scope)
                    changed += 1
            await session.commit()
        finally:
            await session.close()
    return changed
