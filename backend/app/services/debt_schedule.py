"""Lateness and the reminder schedule for money owed to the account holder.

Pure functions, no database. A caller supplies the charges, payments and what
has already been sent; this module says what (if anything) goes today.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Charge:
    on: date
    amount: Decimal


@dataclass(frozen=True)
class Debt:
    owed: Decimal
    due_on: date | None  # due date of the oldest unpaid charge
    currency: str


@dataclass(frozen=True)
class Level:
    number: int
    start_days: int  # level 0: days before due; others: days late
    every_days: int | None
    max_count: int | None


@dataclass(frozen=True)
class Step:
    level: int
    n: int


DEFAULT_LEVELS: tuple[Level, ...] = (
    Level(0, 3, None, 2),
    Level(1, 1, 7, None),
    Level(2, 15, 5, None),
    Level(3, 30, 3, 4),
)

# (sent_on, level, for_due_on)
Sent = tuple[date, int, date]


def oldest_unpaid(
    charges: list[Charge], paid: Decimal, term_days: int
) -> tuple[Decimal, date | None]:
    """FIFO: payments clear the oldest charges first.

    Returns (owed, due date of the oldest charge not fully paid); due is None if nothing is owed.
    """
    ordered = sorted(charges, key=lambda c: c.on)
    owed = sum((c.amount for c in ordered), Decimal(0)) - paid
    if owed <= 0:
        return owed, None
    remaining = paid
    for c in ordered:
        if remaining >= c.amount:
            remaining -= c.amount
            continue
        return owed, c.on + timedelta(days=term_days)
    return owed, None


def climbed_level(days_late: int, levels: tuple[Level, ...]) -> int | None:
    """Highest late level (1 and up) whose start has been reached."""
    reached = [lv.number for lv in levels if lv.number >= 1 and lv.start_days <= days_late]
    return max(reached) if reached else None


def _done(sent: list[Sent], level: int, due_on: date) -> int:
    return sum(1 for _, lv, due in sent if lv == level and due == due_on)


def final_reached(debt: Debt, levels: tuple[Level, ...], sent: list[Sent]) -> bool:
    final = next((lv for lv in levels if lv.number == 3), None)
    if final is None or final.max_count is None or debt.due_on is None:
        return False
    return _done(sent, 3, debt.due_on) >= final.max_count


def next_step(
    debt: Debt,
    today: date,
    levels: tuple[Level, ...],
    heads_up: bool,
    hold_level: int | None,
    raised_level: int | None,
    paused_until: date | None,
    ended_for: date | None,
    sent: list[Sent],
) -> Step | None:
    due = debt.due_on
    if due is None or debt.owed <= 0 or ended_for == due:
        return None
    if paused_until is not None and today < paused_until:
        return None
    if any(on == today for on, _, _ in sent):
        return None

    by_number = {lv.number: lv for lv in levels}
    days_late = (today - due).days

    if days_late <= 0:
        lv = by_number.get(0)
        if not heads_up or lv is None:
            return None
        n_done = _done(sent, 0, due)
        if lv.max_count is not None and n_done >= lv.max_count:
            return None
        if n_done == 0:
            return Step(0, 1) if days_late >= -lv.start_days else None
        return Step(0, n_done + 1) if days_late == 0 else None

    if final_reached(debt, levels, sent):
        return None

    effective = climbed_level(days_late, levels)
    if hold_level is not None and effective is not None:
        effective = min(effective, max(hold_level, 1))
    if raised_level is not None:
        effective = raised_level if effective is None else max(effective, raised_level)
    lv = by_number.get(effective) if effective is not None else None
    if lv is None or lv.number < 1:
        return None

    n_done = _done(sent, lv.number, due)
    if lv.max_count is not None and n_done >= lv.max_count:
        return None
    if n_done == 0:
        return Step(lv.number, 1)
    last = max(on for on, _, _ in sent)
    if lv.every_days is not None and (today - last).days >= lv.every_days:
        return Step(lv.number, n_done + 1)
    return None
