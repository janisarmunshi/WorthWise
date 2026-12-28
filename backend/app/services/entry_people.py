"""Who can see a repeating entry: the members it may be assigned to, and the only people told about it.

The rule is the list's own (``api.v1.recurring.recurring_visible``): permission to make entries and access
to the entry's project, evaluated for any member the way the morning email does (``member_context``).
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.enums import MemberStatus
from app.models.household import HouseholdMember
from app.models.user import AppUser

ENTRY_PERMISSION = "transaction.create"


def can_see_entry(session, user: AppUser, member: HouseholdMember | None, project_id: uuid.UUID) -> bool:
    """True when this member is active and may see a repeating entry in that project.
    ``member.project_access`` must be loaded."""
    if member is None or member.status != MemberStatus.active:
        return False
    from app.services.reminders import member_context

    ctx = member_context(session, user, member)
    return ctx.has_permission(ENTRY_PERMISSION) and ctx.can_access_project(project_id)


async def people(session, household_id: uuid.UUID) -> dict[uuid.UUID, tuple[HouseholdMember, AppUser]]:
    """Every member of the organisation with their sign-in, project access loaded."""
    rows = (await session.execute(
        select(HouseholdMember, AppUser).join(AppUser, AppUser.id == HouseholdMember.user_id)
        .where(HouseholdMember.household_id == household_id).options(selectinload(HouseholdMember.project_access))
    )).all()
    return {u.id: (m, u) for m, u in rows}


def eligible(session, everyone: dict[uuid.UUID, tuple[HouseholdMember, AppUser]], project_id: uuid.UUID) -> list[uuid.UUID]:
    """The members who may be assigned an entry in this project."""
    return [uid for uid, (m, u) in everyone.items() if can_see_entry(session, u, m, project_id)]
