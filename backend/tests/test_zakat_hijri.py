"""Hijri calendar service: Umm al-Qura (library), tabular (in-house), local offset, anniversaries."""

from __future__ import annotations

from datetime import date, timedelta

from app.services.zakat.hijri import (
    HijriDate,
    format_hijri,
    month_length,
    next_occurrence,
    to_gregorian,
    to_hijri,
)


def test_umm_al_qura_known_dates():
    assert to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura") == date(2024, 3, 11)
    assert to_gregorian(HijriDate(1446, 1, 1), "umm_al_qura") == date(2024, 7, 7)
    assert to_gregorian(HijriDate(1403, 2, 17), "umm_al_qura") == date(1982, 12, 2)
    assert to_hijri(date(2024, 3, 11), "umm_al_qura") == HijriDate(1445, 9, 1)


def test_tabular_epoch_and_cycle():
    assert to_gregorian(HijriDate(1, 1, 1), "tabular") == date(622, 7, 19)  # civil (Friday) epoch, proleptic Gregorian
    leap = {2, 5, 7, 10, 13, 16, 18, 21, 24, 26, 29}
    for y in range(1441, 1471):
        assert month_length(y, 12, "tabular") == (30 if y % 30 in leap else 29)
        assert [month_length(y, m, "tabular") for m in range(1, 12)] == [30, 29] * 5 + [30]


def test_round_trip_both_calendars():
    for cal in ("umm_al_qura", "tabular"):
        d = date(2020, 1, 1)
        while d < date(2030, 1, 1):
            assert to_gregorian(to_hijri(d, cal), cal) == d
            d += timedelta(days=13)


def test_calendars_stay_within_two_days():
    for y in range(1440, 1461):
        for m in range(1, 13):
            a = to_gregorian(HijriDate(y, m, 1), "umm_al_qura")
            b = to_gregorian(HijriDate(y, m, 1), "tabular")
            assert abs((a - b).days) <= 2


def test_offset_moves_local_month_later():
    base = to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura")
    assert to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura", offset=1) == base + timedelta(days=1)
    assert to_hijri(base + timedelta(days=1), "umm_al_qura", offset=1) == HijriDate(1445, 9, 1)
    assert to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura", offset=-2) == base - timedelta(days=2)


def test_next_occurrence_rolls_to_next_year():
    occ = next_occurrence(8, 5, date(2030, 12, 31), "umm_al_qura")
    assert occ.gregorian >= date(2030, 12, 31) and occ.hijri.month == 8 and occ.hijri.day == 5
    again = next_occurrence(8, 5, occ.gregorian + timedelta(days=1), "umm_al_qura")
    assert again.hijri.year == occ.hijri.year + 1 and 353 <= (again.gregorian - occ.gregorian).days <= 356


def test_next_occurrence_on_the_day_itself():
    day = to_gregorian(HijriDate(1447, 8, 5), "umm_al_qura")
    assert next_occurrence(8, 5, day, "umm_al_qura").gregorian == day


def test_day_30_falls_back_to_29_and_says_so():
    y = next(y for y in range(1445, 1470) if month_length(y, 8, "umm_al_qura") == 29)
    start = to_gregorian(HijriDate(y, 1, 1), "umm_al_qura")
    occ = next_occurrence(8, 30, start, "umm_al_qura")
    assert occ.hijri == HijriDate(y, 8, 29) and occ.shortened is True


def test_outside_library_range_is_approximate():
    h = to_hijri(date(2090, 1, 1), "umm_al_qura")
    assert h.approximate is True and to_gregorian(h, "umm_al_qura") == date(2090, 1, 1)


def test_format():
    assert format_hijri(HijriDate(1448, 8, 5)) == "5 Sha'ban 1448 AH"
