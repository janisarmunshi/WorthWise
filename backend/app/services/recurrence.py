"""Dates of a recurring schedule. Occurrence ``n`` is always computed from the start date, so a
monthly entry on the 31st returns to the 31st after a short month instead of drifting to the 28th.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

FREQUENCIES = ("daily", "weekly", "monthly", "yearly")


def _add_months(start: date, months: int) -> date:
    year, month0 = divmod(start.month - 1 + months, 12)
    year += start.year
    return date(year, month0 + 1, min(start.day, calendar.monthrange(year, month0 + 1)[1]))


def occurrence(start: date, frequency: str, interval: int, index: int) -> date:
    """The ``index``-th date (0 is the start date itself)."""
    if frequency == "daily":
        return start + timedelta(days=interval * index)
    if frequency == "weekly":
        return start + timedelta(weeks=interval * index)
    if frequency == "monthly":
        return _add_months(start, interval * index)
    if frequency == "yearly":
        return _add_months(start, 12 * interval * index)
    raise ValueError(f"unknown frequency: {frequency}")


def first_index_after(
    start: date, frequency: str, interval: int, after: date | None, *, limit: int = 20000
) -> int:
    """The first occurrence index that falls after ``after`` (or 0 when nothing was done yet)."""
    if after is None:
        return 0
    for index in range(limit):
        if occurrence(start, frequency, interval, index) > after:
            return index
    return limit


def upcoming(
    start: date, frequency: str, interval: int, index: int, *, end: date | None = None,
    remaining: int | None = None, count: int = 3,
) -> list[date]:
    """The next ``count`` dates from ``index``, stopping at the end date or the remaining count."""
    out: list[date] = []
    while len(out) < count:
        if remaining is not None and len(out) >= remaining:
            break
        due = occurrence(start, frequency, interval, index + len(out))
        if end is not None and due > end:
            break
        out.append(due)
    return out
