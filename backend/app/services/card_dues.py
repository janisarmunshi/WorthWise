"""Credit card payments for the morning email: which statement a payment pays, and what is left.

Worked out from the books each morning, never stored: a statement is the card's balance owed at the
end of its statement day, and what is left is that less the payments and refunds put on the card
since. Amounts follow the reader's balance view, so someone without hidden amounts sees the visible
part only.
"""

from __future__ import annotations

import calendar
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import select

from app.models.account import Account
from app.models.enums import EntryDirection, NormalBalance, TransactionStatus
from app.models.transaction import Transaction, TransactionLine
from app.services.balances import BalanceView, _visible_sums, view_conditions
from app.services.headings import heading_ids
from app.services.hidden_amounts import attach_key

OVERDUE_DAYS = 7  # an unpaid card payment stays in the email this long after its due date
CENT = Decimal("0.01")


def _on(year: int, month: int, day: int) -> date:
    """``day`` of that month, or its last day when the month is shorter."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _prev_month(d: date) -> tuple[int, int]:
    return (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)


def statement_date_for(due: date, statement_day: int) -> date:
    """The last statement day before ``due``: the statement that payment pays."""
    same = _on(due.year, due.month, statement_day)
    return same if same < due else _on(*_prev_month(due), statement_day)


def due_dates_near(due_day: int, start: date, end: date) -> list[date]:
    """Due dates from ``OVERDUE_DAYS`` before ``start`` up to ``end``."""
    first = start - timedelta(days=OVERDUE_DAYS)
    out: list[date] = []
    year, month = first.year, first.month
    while (year, month) <= (end.year, end.month):
        d = _on(year, month, due_day)
        if first <= d <= end:
            out.append(d)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def minimum_of(left: Decimal, percent) -> Decimal | None:
    """The estimated minimum payment, rounded down to whole cents (as the Dashboard shows it)."""
    if percent in (None, ""):
        return None
    return (left * Decimal(str(percent)) / 100).quantize(CENT, rounding=ROUND_DOWN)


@dataclass(frozen=True)
class CardDue:
    account_id: uuid.UUID
    name: str
    due: date
    currency: str  # "" when the figures are in several currencies
    statement: Decimal | None  # None without a statement day: ``left`` is then today's balance
    paid: Decimal
    left: Decimal
    minimum: Decimal | None


async def _by_currency(db, account: Account, conditions: list, view: BalanceView | None) -> dict[str, dict]:
    sums = await _visible_sums(
        db, [Transaction.currency, TransactionLine.direction],
        [
            Transaction.household_id == account.household_id,
            Transaction.status == TransactionStatus.posted,
            Transaction.deleted_at.is_(None),
            TransactionLine.account_id == account.id,
            *view_conditions(view),
            *conditions,
        ],
        view,
    )
    out: dict[str, dict] = {}
    for (currency, direction), total in sums.items():
        out.setdefault(currency, {})[direction] = total
    return out


async def card_dues(db, household_id: uuid.UUID, today: date, end: date, view: BalanceView | None) -> list[CardDue]:
    """Card payments due between ``today`` and ``end``, or due in the last ``OVERDUE_DAYS`` days and
    still unpaid, with something left to pay."""
    accounts = (
        await db.execute(
            select(Account).where(
                Account.household_id == household_id, Account.is_active.is_(True),
                Account.normal_balance == NormalBalance.credit,
                Account.details["kind"].astext == "card", Account.details["due_day"].is_not(None),
            )
        )
    ).scalars().all()
    if not accounts:
        return []
    headings = await heading_ids(db, household_id=household_id)
    await attach_key(db, household_id)  # this household's key, for the hidden parts the reader may see
    out: list[CardDue] = []
    for account in accounts:
        if account.id in headings:
            continue
        details = account.details or {}
        due_day, statement_day = int(details["due_day"]), details.get("statement_day")
        for due in due_dates_near(due_day, today, end):
            cut = statement_date_for(due, int(statement_day)) if statement_day else today
            issued = bool(statement_day) and cut <= today  # a statement still to come shows what is owed today
            if not issued:
                cut = today
            owed = await _by_currency(db, account, [Transaction.date <= cut], view)
            paid: dict[str, dict] = {}
            if issued:
                paid = await _by_currency(db, account, [Transaction.date > cut, Transaction.date <= today,
                                                        TransactionLine.direction == EntryDirection.debit], view)
            figures: dict[str, tuple[Decimal, Decimal]] = {}
            for currency in owed.keys() | paid.keys():
                o = owed.get(currency, {})
                stmt = o.get(EntryDirection.credit, Decimal("0")) - o.get(EntryDirection.debit, Decimal("0"))
                figures[currency] = (stmt, paid.get(currency, {}).get(EntryDirection.debit, Decimal("0")))
            if not any(s - p > 0 for s, p in figures.values()):
                continue
            if len(figures) > 1:
                out.append(CardDue(account.id, account.name, due, "", None, Decimal("0"), Decimal("0"), None))
                continue
            (currency, (stmt, p)), = figures.items()
            left = stmt - p
            out.append(CardDue(account.id, account.name, due, currency, stmt if issued else None, p, left,
                               minimum_of(left, details.get("min_due_percent"))))
    return out
