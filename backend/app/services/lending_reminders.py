"""Money lent: who the lender is and the one wording every reminder uses."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.core import db as core_db
from app.core.config import settings
from app.core.crypto import derive_key
from app.models.enums import MemberStatus
from app.models.household import HouseholdMember
from app.models.lending import LEND, REPAY, WRITE_OFF, Lending, LendingEntry
from app.models.user import AppUser


@dataclass
class Lender:
    name: str
    email: str | None
    time_zone: str | None
    user_id: uuid.UUID | None = None


@dataclass
class Message:
    subject: str
    text: str


def _lender(user: AppUser) -> Lender:
    return Lender(name=(user.display_name or "").strip() or user.email or "the lender", email=user.email, time_zone=user.time_zone, user_id=user.id)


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


ZERO = Decimal(0)


def totals(entries) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """(lent, repaid, written off, interest received)."""
    lent = sum((Decimal(e.principal) for e in entries if e.kind == LEND), ZERO)
    repaid = sum((Decimal(e.principal) for e in entries if e.kind == REPAY), ZERO)
    written = sum((Decimal(e.principal) for e in entries if e.kind == WRITE_OFF), ZERO)
    interest = sum((Decimal(e.interest) for e in entries if e.kind == REPAY), ZERO)
    return lent, repaid, written, interest


async def owed_for(session, lending_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """What is still outstanding on each loan (lent - repaid - written off); an unknown id is 0."""
    owed = {i: ZERO for i in lending_ids}
    if not lending_ids:
        return owed
    rows = (await session.execute(select(LendingEntry).where(LendingEntry.lending_id.in_(lending_ids)))).scalars()
    by_loan: dict[uuid.UUID, list[LendingEntry]] = {}
    for e in rows:
        by_loan.setdefault(e.lending_id, []).append(e)
    for lid, entries in by_loan.items():
        lent, repaid, written, _ = totals(entries)
        owed[lid] = lent - repaid - written
    return owed


# --- the borrower's link ---------------------------------------------------------------------

_LINK_LABEL = b"worthwise-borrower-link"


def _mac(lending_id: uuid.UUID, version: int) -> str:
    raw = hmac.new(derive_key(_LINK_LABEL), f"{lending_id}:{version}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def borrower_token(lending_id: uuid.UUID, version: int) -> str:
    return f"{lending_id}.{_mac(lending_id, version)}"


def borrower_link(lending_id: uuid.UUID, version: int) -> str:
    return f"{settings.frontend_base_url}/borrower?token={borrower_token(lending_id, version)}"


async def find_by_token(token: str) -> Lending | None:
    """The loan a link belongs to, or None for anything malformed, unknown, wrong or out of date."""
    try:
        head, sep, mac = token.partition(".")
        if not sep or not mac:
            return None
        lending_id = uuid.UUID(head)
        supplied = mac.encode("ascii")
    except (ValueError, AttributeError, UnicodeEncodeError):
        return None
    async with core_db.system_session() as s:
        ln = (await s.execute(select(Lending).where(Lending.id == lending_id))).scalar_one_or_none()
        if ln is None:
            return None
        expected = _mac(ln.id, ln.borrower_link_version or 0).encode("ascii")
        if not hmac.compare_digest(supplied, expected):
            return None
        s.expunge(ln)
        return ln
