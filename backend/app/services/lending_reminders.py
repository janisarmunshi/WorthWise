"""Money lent: who the lender is and the one wording every reminder uses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.models.enums import MemberStatus
from app.models.household import HouseholdMember
from app.models.lending import Lending
from app.models.user import AppUser


@dataclass
class Lender:
    name: str
    email: str | None
    time_zone: str | None


@dataclass
class Message:
    subject: str
    text: str


def _lender(user: AppUser) -> Lender:
    return Lender(name=(user.display_name or "").strip() or user.email or "the lender", email=user.email, time_zone=user.time_zone)


async def lender_for(session, ln: Lending) -> Lender:
    """The loan's creator; when that account is gone, the household's first active owner.

    Plain selects only, so it works on a request session and on the system session alike."""
    user = None
    if ln.created_by is not None:
        user = (await session.execute(select(AppUser).where(AppUser.id == ln.created_by))).scalar_one_or_none()
    if user is None:
        user = (await session.execute(
            select(AppUser)
            .join(HouseholdMember, HouseholdMember.user_id == AppUser.id)
            .where(HouseholdMember.household_id == ln.household_id, HouseholdMember.org_role == "owner",
                   HouseholdMember.status == MemberStatus.active)
            .order_by(HouseholdMember.created_at, HouseholdMember.id)
            .limit(1)
        )).scalar_one_or_none()
    if user is None:
        return Lender(name="the lender", email=None, time_zone=None)
    return _lender(user)


def fmt_money(amount: Decimal, currency: str) -> str:
    return f"{Decimal(amount):,.2f} {currency}"


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fmt_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def render(person: str, owed: Decimal, currency: str, due_on: date | None, today: date, lender: str,
           interest_rate: Decimal | None, *, footer: str | None = None) -> Message:
    """The reminder. The amount is what is outstanding; interest is only mentioned, never added."""
    amount = fmt_money(owed, currency)
    if due_on is None:
        line = f"This is a friendly reminder that {amount} is still outstanding."
    elif due_on >= today:
        line = f"This is a friendly reminder that {amount} is due on {fmt_date(due_on)}."
    else:
        line = f"This is a friendly reminder that {amount} was due on {fmt_date(due_on)} and is still outstanding."
    lines = [f"Hello {person},", "", line]
    if interest_rate is not None:
        lines.append(f"As agreed, interest is {Decimal(interest_rate).normalize():f}% a year.")
    lines += ["", "Thank you,", lender]
    if footer:
        lines.append(footer)
    return Message(subject=f"A reminder about the money from {lender}", text="\n".join(lines))
