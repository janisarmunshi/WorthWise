"""Daily email digest of bills, subscriptions, salaries and loan instalments coming up.

Runs from the 15-minute timer. Each person gets at most one digest a day per organization, in their own
morning, covering what falls due within the number of days they chose (owners and admins default to 3,
everyone else to off), and only for projects they can see.

It also carries, once, the note that reminders to someone who owes money have ended (Final's limit
reached, ``Debtor.ended_for``, even if switched off since): to the person who switched the setup on while they are an active
member, still pass the check switching it on needs and have the morning email on, else to the
first active owner who does (``_told``). The note is marked done only once that email has gone;
before that person's morning, or while nobody qualifies, it waits. A note alone is enough for
the email to go. A stale note (the ended charge paid and reminders restarted, or nothing owed)
is marked done without being sent.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.api.deps import RequestContext
from app.core import db as core_db
from app.core.config import settings
from app.core.security import DEV_ROLE_PERMISSIONS
from app.models.account import Account
from app.models.debtor import Debtor
from app.models.enums import MemberStatus, ProjectAccessLevel
from app.models.household import Household, HouseholdMember, MemberProjectAccess
from app.models.holding import DepositEvent, Holding
from app.models.lending import Lending
from app.models.loan import Loan, LoanInstallment
from app.models.project import Project
from app.models.recurring_entry import RecurringEntry
from app.models.todo import Todo, TodoFolder
from app.models.reminder import DEFAULT_FOR_MANAGERS, ReminderPref
from app.models.user import AppUser
from app.services import mailer
from app.services.card_dues import CardDue, card_dues
from app.services.lending_reminders import (
    clean_name,
    fmt_money,
    fmt_short_date,
    owed_for,
)

log = logging.getLogger(__name__)

SEND_FROM_HOUR = 7  # local time
MANAGER_ROLES = {"owner", "admin"}


@dataclass(frozen=True)
class Due:
    day: date
    title: str
    amount: Decimal | None
    currency: str
    project_id: uuid.UUID
    project: str
    kind: str = "other"  # "lending" for money lent, which has its own visibility rule
    estimate: bool = False  # the amount is a planned figure (deposit interest or maturity), shown with "≈"
    detail: str = ""  # a card payment's figures, written out in full


LENDING = "lending"
HOLDING = "holding"
TODO = "todo"
CARD = "card"
TODO_OVERDUE_DAYS = 7  # an overdue to-do stays in the email this long after its date


def member_context(session, user: AppUser, member: HouseholdMember) -> RequestContext:
    """A stand-in for the member's request context, for the same visibility questions the API asks.

    There is no token here. The member's permissions are what authYantra last gave them (saved on
    each visit), capped by their org role's usual list, so a role an organisation narrowed narrows
    the email too; with nothing saved yet, the role's list. An unknown role gets none.
    ``member.project_access`` must be loaded."""
    perms = frozenset(DEV_ROLE_PERMISSIONS.get(member.org_role or "", ()))
    if member.token_permissions is not None:
        perms &= frozenset(member.token_permissions)
    return RequestContext(db=session, user=user, member=member, household_id=member.household_id, permissions=perms)


def _local_now(now: datetime, tz: str | None) -> datetime:
    try:
        return now.astimezone(ZoneInfo(tz)) if tz else now.astimezone(UTC)
    except ZoneInfoNotFoundError:
        return now.astimezone(UTC)


def entry_amount(lines: list[dict]) -> Decimal | None:
    """What a repeating entry moves: the sum of its debit lines (None when amounts are left blank)."""
    total = Decimal("0")
    for ln in lines or []:
        if ln.get("direction") == "debit":
            if ln.get("amount") in (None, ""):
                return None
            total += Decimal(str(ln["amount"]))
    return total or None


def days_for(pref: ReminderPref | None, role: str) -> int:
    if pref is not None and pref.days_before is not None:
        return pref.days_before
    return DEFAULT_FOR_MANAGERS if role in MANAGER_ROLES else 0


def render(
    org: str, items: list[Due], days: int, notes: list[str] | None = None
) -> tuple[str, str]:
    notes = notes or []
    if items or not notes:
        subject = f"Coming up in {org}: {len(items)} item{'s' if len(items) != 1 else ''} in the next {days} day{'s' if days != 1 else ''}"
    else:
        subject = f"Reminders ended in {org}"
    lines = []
    for d in sorted(items, key=lambda x: (x.day, x.title)):
        if d.kind == TODO:
            lines.append(f"- {d.day:%a %d %b}: {d.title} ({d.project})")
            continue
        if d.kind == CARD:
            lines.append(f"- {d.day:%a %d %b}: {d.title} ({d.project}), {d.detail}")
            continue
        money = f"{'≈ ' if d.estimate else ''}{d.amount:,.2f} {d.currency}" if d.amount is not None else d.currency
        lines.append(f"- {d.day:%a %d %b}: {d.title} ({d.project}), {money}")
    parts = []
    if items or not notes:
        parts.append(f"Here is what falls due in {org} over the next {days} day(s):\n\n" + "\n".join(lines))
    if notes:
        parts.append(("" if items else f"News from {org}:\n\n") + "\n".join(notes))
    body = (
        "\n\n".join(parts)
        + f"\n\nOpen CountPanda: {settings.frontend_base_url}\n\n"
        "You get this because email reminders are on in your Profile. You can change how far ahead, or turn them off, there."
    )
    return subject, body


async def _due_items(s, household_id: uuid.UUID, start: date, end: date, projects: dict[uuid.UUID, str]) -> list[Due]:
    items: list[Due] = []
    rec = (
        await s.execute(
            select(RecurringEntry).where(
                RecurringEntry.household_id == household_id, RecurringEntry.active.is_(True),
                RecurringEntry.next_due >= start, RecurringEntry.next_due <= end,
            )
        )
    ).scalars()
    for e in rec:
        items.append(Due(e.next_due, e.name, entry_amount(e.lines), e.currency, e.project_id, projects.get(e.project_id, "")))
    inst = (
        await s.execute(
            select(LoanInstallment, Loan)
            .join(Loan, Loan.id == LoanInstallment.loan_id)
            .where(
                LoanInstallment.household_id == household_id, LoanInstallment.status == "scheduled",
                Loan.active.is_(True), LoanInstallment.due_date >= start, LoanInstallment.due_date <= end,
            )
        )
    ).all()
    for i, loan in inst:
        items.append(Due(i.due_date, f"{loan.name}, instalment {i.number}", i.principal + i.interest, loan.currency,
                         loan.project_id, projects.get(loan.project_id, "")))
    # money lent: due inside the window, or still unpaid and overdue by a whole number of weeks
    lent = (
        await s.execute(
            select(Lending).where(Lending.household_id == household_id, Lending.due_on.is_not(None), Lending.due_on <= end)
        )
    ).scalars().all()
    owed = await owed_for(s, [ln.id for ln in lent])
    for ln in lent:
        left = owed.get(ln.id, Decimal("0"))
        if left <= 0:
            continue
        if ln.due_on >= start:
            title = f"Money lent to {ln.person}"
        elif (start - ln.due_on).days % 7 == 0:
            title = f"Money lent to {ln.person}, overdue since {fmt_short_date(ln.due_on, start)}"
        else:
            continue
        items.append(Due(ln.due_on, title, left, ln.currency, ln.project_id, projects.get(ln.project_id, ""), LENDING))
    # deposits: events waiting for the owner; an overdue interest or maturity stays on the list every day until it is confirmed
    events = (
        await s.execute(
            select(DepositEvent, Holding)
            .join(Holding, Holding.id == DepositEvent.holding_id)
            .where(
                Holding.household_id == household_id, Holding.closed_on.is_(None),
                DepositEvent.status == "waiting", DepositEvent.due_date <= end,
            )
        )
    ).all()
    for e, h in events:
        failed = e.kind == "instalment" and e.last_error is not None
        if not h.is_deposit or (e.due_date < start and e.kind == "instalment" and not failed):
            continue  # an overdue instalment posts on its own timer, unless the timer failed on it
        label = {"interest": "interest to confirm", "maturity": "matures"}.get(e.kind, "RD instalment failed" if failed else "RD instalment")
        title = f"{h.name}: {label}"
        if e.due_date < start:
            title += f", waiting since {fmt_short_date(e.due_date, start)}"
        items.append(Due(e.due_date, title, e.expected, h.currency, h.project_id, projects.get(h.project_id, ""), HOLDING, estimate=e.kind != "instalment"))
    return items


def _month_end(first: date) -> date:
    nxt = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


async def _todo_items(s, member_ctx: RequestContext, household_id: uuid.UUID, today: date, end: date,
                      projects: dict[uuid.UUID, str]) -> list[Due]:
    """Open, dated to-dos due by ``end`` (or overdue by at most a week) that are this person's to hear about.

    A month to-do is due all through its month: listed every morning of it, overdue only once it has ended.

    Titles and dates only: notes never go into an email."""
    from app.services.todo_access import can_hear, is_only_me, live_project_ids

    live = await live_project_ids(s, household_id)
    rows = (
        await s.execute(
            select(Todo, TodoFolder).join(TodoFolder, TodoFolder.id == Todo.folder_id).where(
                Todo.household_id == household_id, Todo.done_at.is_(None), Todo.due_on.is_not(None),
                # a month to-do (stored as its 1st) may still be due weeks after that 1st
                Todo.due_on >= (today - timedelta(days=TODO_OVERDUE_DAYS)).replace(day=1),
                Todo.due_on <= end,
            )
        )
    ).all()
    people = {
        m.user_id: member_context(s, u, m)
        for m, u in (
            await s.execute(
                select(HouseholdMember, AppUser).join(AppUser, AppUser.id == HouseholdMember.user_id)
                .where(HouseholdMember.household_id == household_id, HouseholdMember.status == MemberStatus.active)
                .options(selectinload(HouseholdMember.project_access))
            )
        ).all()
    } if any(t.assignee_id for t, _f in rows) else {}
    items: list[Due] = []
    for t, f in rows:
        last = _month_end(t.due_on) if t.due_is_month else t.due_on
        if last < today - timedelta(days=TODO_OVERDUE_DAYS):
            continue
        who = people.get(t.assignee_id) if t.assignee_id else None
        assignee_can_open = who is not None and f.project_id is not None and who.can_access_project(f.project_id)
        if not can_hear(member_ctx, f, t, live, assignee_can_open):
            continue
        title = f"To-do: {t.title}"
        if t.due_is_month:
            title += f" ({t.due_on:%b %Y})"
        if last < today:
            title += f", overdue since {fmt_short_date(last, today)}"
        private = is_only_me(f, live)
        items.append(Due(t.due_on, title, None, "", f.project_id or household_id,
                         "Only me" if private else projects.get(f.project_id, ""), TODO))
    return items


def card_item(c: CardDue, household_id: uuid.UUID, today: date) -> Due:
    """One card payment as a digest line: the statement, what was paid since, what is left."""
    if c.statement is None:
        detail = f"owed {c.left:,.2f} {c.currency}"
    else:
        detail = f"statement {c.statement:,.2f} {c.currency}"
        if c.paid > 0:
            detail += f", paid {c.paid:,.2f}"
        detail += f", left {c.left:,.2f}"
    if c.minimum is not None:
        detail += f", minimum ≈ {c.minimum:,.2f}"
    if c.due < today:
        detail += f", overdue since {fmt_short_date(c.due, today)}"
    return Due(c.due, f"{c.name} payment due", None, c.currency, household_id, "Card", CARD, detail=detail)


def ended_line(name: str, owed: str) -> str:
    """The one-time note that the final reminders went: no account or project named."""
    return f"Reminders to {name} have ended: the final reminders went and {owed} is still owed."


# an active member with an email, and whether their morning email is on
Member = tuple[HouseholdMember, AppUser, bool]


async def _may_be_told(
    session, user: AppUser, member: HouseholdMember, account: Account, loan
) -> bool:
    """The check switching the setup on needs: on a loan, transaction.create and write access to
    the loan's project; otherwise account.manage and full amounts in every project the account is
    used in."""
    from fastapi import HTTPException

    from app.api.v1.debt_reminders import _may_change_loan, _may_manage

    ctx = member_context(session, user, member)
    try:
        if loan is not None:
            _may_change_loan(ctx, loan)
        else:
            await _may_manage(ctx, account)
    except HTTPException:
        return False
    return True


async def _told(
    session, d: Debtor, account: Account, loan, members: list[Member]
) -> uuid.UUID | None:
    """Who hears that a setup's reminders ended: the person who switched it on (a loan's creator
    when nobody is recorded, as for the sender) while they are an active member, still pass the
    switch-on check and have the morning email on; otherwise the first active owner who does.
    None: it waits."""
    preferred = d.set_up_by or (loan.created_by if loan is not None else None)
    owners = sorted(
        (x for x in members if x[0].org_role == "owner"), key=lambda x: (x[0].created_at, x[0].id)
    )
    order = [x for x in members if x[1].id == preferred]
    order += [x for x in owners if x[1].id != preferred]
    for member, user, email_on in order:
        if email_on and await _may_be_told(session, user, member, account, loan):
            return user.id
    return None


async def _mark_noted(session, debtor_id: uuid.UUID, ended_for: date) -> None:
    """Told once; a newer end recorded meanwhile is told again."""
    await session.execute(
        update(Debtor)
        .where(Debtor.id == debtor_id, Debtor.ended_for == ended_for)
        .values(ended_noted=True)
    )


async def _ended_notes(
    household_id: uuid.UUID,
    owner_id: uuid.UUID,
    members: list[Member],
    planned: dict[tuple[uuid.UUID, uuid.UUID], date],
    today_utc: date,
) -> dict[tuple[uuid.UUID, uuid.UUID], list[tuple[uuid.UUID, date, str]]]:
    """One household's not-yet-noted ended setups, by (household, person told), for the people
    getting an email now (``planned``: their local today). Each is (debtor id, its ended_for, the
    line). Worked out in the household's own session, so under its own line key. A stale note (the
    ended charge paid, or nothing owed) is marked done without being sent."""
    from app.services.debt_accounts import account_debt, loan_for
    from app.services.nominees import scoped_session

    out: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[uuid.UUID, date, str]]] = {}
    session = await scoped_session(household_id, owner_id)
    try:
        rows = (
            await session.execute(
                select(Debtor, Account)
                .join(Account, Account.id == Debtor.account_id)
                .where(
                    Debtor.household_id == household_id,
                    # a setup switched off after it ended is still told
                    Debtor.ended_for.is_not(None),
                    Debtor.ended_noted.is_(False),
                )
                .order_by(Debtor.created_at, Debtor.id)
            )
        ).all()
        for d, account in rows:
            debtor_id = d.id
            try:
                async with session.begin_nested():  # one bad account leaves the others' notes alone
                    loan = await loan_for(session, d.account_id)
                    to = await _told(session, d, account, loan, members)
                    key = (household_id, to)
                    today = planned.get(key, today_utc)
                    debt = await account_debt(session, household_id, account, d, today)
                    if debt is None or debt.owed <= 0 or debt.due_on != d.ended_for:
                        # reminders restarted for a newer charge, or nothing owed: stale
                        await _mark_noted(session, d.id, d.ended_for)
                        continue
                    if to is None or key not in planned:
                        continue  # nobody to tell, or no email for them now: it waits
                    owed = fmt_money(debt.owed, debt.currency)
                    line = ended_line(clean_name(d.name, "them"), owed)
                    out.setdefault(key, []).append((d.id, d.ended_for, line))
            except Exception:  # noqa: BLE001
                log.exception("ended-reminder note for debtor %s failed", debtor_id)
        await session.commit()
    finally:
        await session.close()
    return out


async def run_reminders(now: datetime | None = None) -> int:
    """Send today's digests that are due; returns how many emails went out."""
    from app.services.nominees import scoped_session  # same scoped-session helper

    now = now or datetime.now(UTC)
    sent = 0
    async with core_db.system_session() as s:
        rows = (
            await s.execute(
                select(HouseholdMember, AppUser, Household.name, Household.owner_user_id)
                .join(AppUser, AppUser.id == HouseholdMember.user_id)
                .join(Household, Household.id == HouseholdMember.household_id)
                .where(HouseholdMember.status == MemberStatus.active, Household.is_active.is_(True), AppUser.email.is_not(None))
                .options(selectinload(HouseholdMember.project_access))
            )
        ).all()
        prefs = {(p.household_id, p.user_id): p for p in (await s.execute(select(ReminderPref))).scalars()}
        plan: list[tuple[uuid.UUID, uuid.UUID, str, str, date, list[Due], int]] = []
        project_names: dict[uuid.UUID, dict[uuid.UUID, str]] = {}
        people: dict[uuid.UUID, list[Member]] = {}
        owner_of: dict[uuid.UUID, uuid.UUID] = {}
        for member, user, org, owner_id in rows:
            pref = prefs.get((member.household_id, user.id))
            days = days_for(pref, member.org_role)
            people.setdefault(member.household_id, []).append((member, user, days > 0))
            owner_of[member.household_id] = owner_id
            if days <= 0:
                continue
            local = _local_now(now, user.time_zone)
            today = local.date()
            if local.hour < SEND_FROM_HOUR or (pref and pref.last_sent_on and pref.last_sent_on >= today):
                continue
            if member.household_id not in project_names:
                project_names[member.household_id] = {
                    p.id: p.name for p in (await s.execute(select(Project).where(Project.household_id == member.household_id))).scalars()
                }
            items = await _due_items(s, member.household_id, today, today + timedelta(days=days), project_names[member.household_id])
            if member.org_role not in MANAGER_ROLES:
                allowed = set(
                    (
                        await s.execute(
                            select(MemberProjectAccess.project_id).where(
                                MemberProjectAccess.member_id == member.id,
                                MemberProjectAccess.access_level != ProjectAccessLevel.none,
                            )
                        )
                    ).scalars()
                )
                items = [i for i in items if i.project_id in allowed]
                # money lent and deposits: only what the member could open in the app (the API's _visible rule)
                ctx = member_context(s, user, member)
                items = [i for i in items if i.kind not in (LENDING, HOLDING) or ctx.sees_item_in(i.project_id)]
            ctx = member_context(s, user, member)
            items += await _todo_items(s, ctx, member.household_id, today,
                                       today + timedelta(days=days), project_names[member.household_id])
            if ctx.sees_all_projects:  # a card's balance spans every project
                try:
                    async with s.begin_nested():  # a failed query here leaves the shared session usable
                        view = await ctx.balance_view()
                        cards = await card_dues(s, member.household_id, today, today + timedelta(days=days), view)
                    items += [card_item(c, member.household_id, today) for c in cards]
                except Exception:  # the rest of the email still goes out
                    log.exception("card payments for the morning email failed in household %s", member.household_id)
            plan.append((member.household_id, user.id, user.email, org, today, items, days))
        planned = {(p[0], p[1]): p[4] for p in plan}
        pending = set(
            (
                await s.execute(
                    select(Debtor.household_id).where(
                        Debtor.ended_for.is_not(None),
                        Debtor.ended_noted.is_(False),
                    ).distinct()
                )
            ).scalars()
        )
        ended: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[uuid.UUID, date, str]]] = {}
        for household_id in pending & {h for h, _u in planned}:
            try:  # each household on its own: one failing never stops the others' notes
                ended.update(await _ended_notes(
                    household_id, owner_of[household_id], people[household_id], planned,
                    now.astimezone(UTC).date(),
                ))
            except Exception:  # noqa: BLE001 - the email still goes out; the notes wait
                log.exception("ended-reminder notes for household %s failed", household_id)

    for household_id, user_id, email, org, today, items, days in plan:
        notes = ended.get((household_id, user_id), [])
        mailed = False
        if items or notes:
            subject, body = render(org, items, days, [line for _i, _f, line in notes])
            mailer.send(email, subject, body)
            sent += 1
            mailed = True
        session = await scoped_session(household_id, user_id)
        try:
            pref = (
                await session.execute(
                    select(ReminderPref).where(ReminderPref.household_id == household_id, ReminderPref.user_id == user_id)
                )
            ).scalar_one_or_none()
            if pref is None:
                pref = ReminderPref(household_id=household_id, user_id=user_id, days_before=None)
                session.add(pref)
            pref.last_sent_on = today
            if mailed:
                for debtor_id, ended_for, _line in notes:
                    await _mark_noted(session, debtor_id, ended_for)
            await session.commit()
        finally:
            await session.close()
    return sent
