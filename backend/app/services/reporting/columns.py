"""Date ranges and report columns. Pure."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

DAY = timedelta(days=1)


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def add_months(d: date, months: int) -> date:
    """``d`` moved by whole months, clamped to the target month's last day."""
    index = d.year * 12 + (d.month - 1) + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _is_month_end(d: date) -> bool:
    return d == month_end(d.year, d.month)


def fiscal_year_start(d: date, start_month: int) -> date:
    return date(d.year if d.month >= start_month else d.year - 1, start_month, 1)


def previous_period(date_from: date, date_to: date) -> tuple[date, date]:
    """The period just before. Whole months are matched with whole months."""
    if date_from.day == 1 and _is_month_end(date_to):
        months = (date_to.year - date_from.year) * 12 + date_to.month - date_from.month + 1
        return add_months(date_from, -months), date_from - DAY
    length = date_to - date_from
    end = date_from - DAY
    return end - length, end


def same_period_last_year(date_from: date, date_to: date) -> tuple[date, date]:
    end = add_months(date_to, -12)
    if _is_month_end(date_to):
        end = month_end(end.year, end.month)
    return add_months(date_from, -12), end


def period_slices(date_from: date, date_to: date, by: str, fiscal_start: int) -> list[tuple[str, date, date]]:
    """``(label, from, to)`` per month, financial quarter or financial year, clipped to the range."""
    months = {"month": 1, "quarter": 3, "year": 12}[by]
    if by == "month":
        start = date(date_from.year, date_from.month, 1)
    else:
        start = fiscal_year_start(date_from, fiscal_start)
        while add_months(start, months) <= date_from:
            start = add_months(start, months)
    out = []
    while start <= date_to:
        end = add_months(start, months) - DAY
        if by == "month":
            label = f"{start.year}-{start.month:02d}"
        elif by == "year" and fiscal_start == 1:
            label = str(start.year)
        else:
            label = f"{start.year}-{start.month:02d} to {end.year}-{end.month:02d}"
        out.append((label, max(start, date_from), min(end, date_to)))
        start = end + DAY
    return out


def net_worth_points(date_from: date, date_to: date) -> list[date]:
    """Chart dates: daily up to 92 days, weekly up to 2 years, month ends beyond. Ends on
    ``date_to``."""
    days = (date_to - date_from).days + 1
    points: list[date] = []
    if days <= 92:
        points = [date_from + timedelta(n) for n in range(days)]
    elif days <= 731:
        points = [date_from + timedelta(n) for n in range(0, days, 7)]
    else:
        year, month = date_from.year, date_from.month
        while month_end(year, month) < date_to:
            points.append(month_end(year, month))
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    if not points or points[-1] != date_to:
        points.append(date_to)
    return points
