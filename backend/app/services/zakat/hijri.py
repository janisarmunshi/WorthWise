"""Hijri dates for Zakat Manager: every Hijri date CountPanda shows or reminds about comes from here.

Two calendars:

* ``umm_al_qura``: the official Saudi calendar, from the ``hijridate`` library's tables (1343–1500 AH,
  1924–2077). Outside that range the tabular calendar stands in and the date is marked ``approximate``.
* ``tabular``: the arithmetic (civil, Friday-epoch) Islamic calendar: 30-year cycle, leap years
  2, 5, 7, 10, 13, 16, 18, 21, 24, 26, 29, months alternating 30 and 29 days.

``offset`` is the person's local adjustment (−2..+2 days): their month starts ``offset`` days after the chosen
calendar's, because local moon sighting often differs. It shifts dates both ways, never month lengths.

An anniversary is a Hijri month and day kept as the person chose it. When the day is 30 and the month has
29 days that year, the occurrence falls on the 29th and says so (``shortened``); the intended day is never
rewritten.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from hijridate import Gregorian, Hijri

Calendar = Literal["umm_al_qura", "tabular"]
CALENDARS: tuple[str, ...] = ("umm_al_qura", "tabular")

MONTH_NAMES: tuple[str, ...] = (
    "Muharram", "Safar", "Rabi' al-Awwal", "Rabi' al-Thani", "Jumada al-Ula", "Jumada al-Akhirah",
    "Rajab", "Sha'ban", "Ramadan", "Shawwal", "Dhu al-Qa'dah", "Dhu al-Hijjah",
)

_JDN_OFFSET = 1721425  # date.toordinal() + this = Julian day number
_EPOCH = 1948440  # Julian day number of 1 Muharram 1 AH, civil epoch


@dataclass(frozen=True)
class HijriDate:
    year: int
    month: int
    day: int
    approximate: bool = False  # worked out with the tabular calendar outside the Umm al-Qura tables


@dataclass(frozen=True)
class Occurrence:
    hijri: HijriDate
    gregorian: date
    shortened: bool  # the intended day 30 does not occur in that month this year; the 29th is used


# --- tabular -------------------------------------------------------------------------------------------

def _tab_jdn(y: int, m: int, d: int) -> int:
    return d + (59 * (m - 1) + 1) // 2 + (y - 1) * 354 + (3 + 11 * y) // 30 + _EPOCH - 1


def _tab_from_jdn(jdn: int) -> tuple[int, int, int]:
    y = (30 * (jdn - _EPOCH) + 10646) // 10631
    m = 1
    while m < 12 and _tab_jdn(y, m + 1, 1) <= jdn:
        m += 1
    return y, m, jdn - _tab_jdn(y, m, 1) + 1


def _tab_month_length(y: int, m: int) -> int:
    if m < 12:
        return _tab_jdn(y, m + 1, 1) - _tab_jdn(y, m, 1)
    return _tab_jdn(y + 1, 1, 1) - _tab_jdn(y, 12, 1)


# --- the two calendars without offset ------------------------------------------------------------------

def _base_to_hijri(d: date, calendar: Calendar) -> HijriDate:
    if calendar == "umm_al_qura":
        try:
            h = Gregorian(d.year, d.month, d.day).to_hijri()
            return HijriDate(h.year, h.month, h.day)
        except OverflowError:
            y, m, day = _tab_from_jdn(d.toordinal() + _JDN_OFFSET)
            return HijriDate(y, m, day, approximate=True)
    y, m, day = _tab_from_jdn(d.toordinal() + _JDN_OFFSET)
    return HijriDate(y, m, day)


def _in_uq_range(y: int, m: int) -> bool:
    try:
        Hijri(y, m, 1)
        return True
    except OverflowError:
        return False


def _base_to_gregorian(h: HijriDate, calendar: Calendar) -> date:
    if calendar == "umm_al_qura" and not h.approximate and _in_uq_range(h.year, h.month):
        g = Hijri(h.year, h.month, h.day).to_gregorian()
        return date(g.year, g.month, g.day)
    return date.fromordinal(_tab_jdn(h.year, h.month, h.day) - _JDN_OFFSET)


# --- public --------------------------------------------------------------------------------------------

def month_length(year: int, month: int, calendar: Calendar) -> int:
    """29 or 30 days, in the chosen calendar (the tabular length outside the Umm al-Qura tables)."""
    if calendar == "umm_al_qura" and _in_uq_range(year, month):
        return Hijri(year, month, 1).month_length()
    return _tab_month_length(year, month)


def to_hijri(d: date, calendar: Calendar, offset: int = 0) -> HijriDate:
    return _base_to_hijri(d - timedelta(days=offset), calendar)


def to_gregorian(h: HijriDate, calendar: Calendar, offset: int = 0) -> date:
    return _base_to_gregorian(h, calendar) + timedelta(days=offset)


def next_occurrence(month: int, day: int, on_or_after: date, calendar: Calendar, offset: int = 0) -> Occurrence:
    """The first time the Hijri month and day occur on or after ``on_or_after`` (in the person's local calendar)."""
    start = to_hijri(on_or_after, calendar, offset)
    for year in (start.year, start.year + 1):
        length = month_length(year, month, calendar)
        actual = min(day, length)
        approximate = calendar == "umm_al_qura" and not _in_uq_range(year, month)
        h = HijriDate(year, month, actual, approximate=approximate)
        g = to_gregorian(h, calendar, offset)
        if g >= on_or_after:
            return Occurrence(hijri=h, gregorian=g, shortened=actual < day)
    raise AssertionError("a Hijri month recurs within two Hijri years")  # pragma: no cover


def format_hijri(h: HijriDate) -> str:
    return f"{h.day} {MONTH_NAMES[h.month - 1]} {h.year} AH"
