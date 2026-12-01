"""Periods, comparisons, column slices and chart points."""

from datetime import date

from app.services.reporting.columns import (
    fiscal_year_start,
    net_worth_points,
    period_slices,
    previous_period,
    same_period_last_year,
)


def d(m, day, y=2026):
    return date(y, m, day)


def test_fiscal_year_start():
    assert fiscal_year_start(d(3, 31), 1) == d(1, 1)
    assert fiscal_year_start(d(3, 31), 4) == d(4, 1, 2025)
    assert fiscal_year_start(d(4, 1), 4) == d(4, 1)


def test_previous_period_of_whole_months_is_whole_months():
    assert previous_period(d(3, 1), d(3, 31)) == (d(2, 1), d(2, 28))
    assert previous_period(d(4, 1), d(6, 30)) == (d(1, 1), d(3, 31))
    assert previous_period(d(1, 1), d(12, 31)) == (d(1, 1, 2025), d(12, 31, 2025))


def test_previous_period_of_other_ranges_has_the_same_length():
    assert previous_period(d(3, 10), d(3, 19)) == (d(2, 28), d(3, 9))


def test_same_period_last_year_keeps_month_ends():
    assert same_period_last_year(d(2, 1), d(2, 28, 2025 + 4)) == (d(2, 1, 2025), d(2, 29, 2028))
    assert same_period_last_year(d(2, 29, 2028), d(3, 5, 2028)) == (d(2, 28, 2027), d(3, 5, 2027))


def test_slices_follow_the_financial_year():
    quarters = period_slices(d(4, 15), d(9, 30), "quarter", 4)
    assert [(a, b) for _label, a, b in quarters] == [(d(4, 15), d(6, 30)), (d(7, 1), d(9, 30))]
    years = period_slices(d(1, 1), d(12, 31), "year", 4)
    assert [(a, b) for _label, a, b in years] == [(d(1, 1), d(3, 31)), (d(4, 1), d(12, 31))]
    months = period_slices(d(1, 20), d(2, 10), "month", 1)
    assert [label for label, _a, _b in months] == ["2026-01", "2026-02"]


def test_point_spacing_and_last_point():
    daily = net_worth_points(d(1, 1), d(4, 2))  # 92 days
    assert len(daily) == 92 and daily[-1] == d(4, 2)
    weekly = net_worth_points(d(1, 1), d(4, 3))
    assert weekly[1] == d(1, 8) and weekly[-1] == d(4, 3)
    monthly = net_worth_points(d(1, 1, 2024), d(3, 15))
    assert monthly[0] == d(1, 31, 2024) and monthly[-1] == d(3, 15)
    assert len(monthly) == 27
