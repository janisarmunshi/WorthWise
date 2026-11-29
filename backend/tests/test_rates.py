"""Rate lookup: valid-from dates, household over global, newer of direct and inverse, bridging."""

from datetime import date
from decimal import Decimal

from app.services.rates import RateBook, RateRow


def row(base, quote, rate, day, *, household=True):
    return RateRow(base=base, quote=quote, rate=Decimal(rate), as_of=date(2026, 1, day),
                   household=household)


def look(rows, base="AAA", quote="BBB", day=20, bridge=None):
    return RateBook(rows, bridge).lookup(base, quote, date(2026, 1, day))


def test_same_currency_is_one():
    assert look([], "AAA", "AAA") == Decimal(1)


def test_rate_applies_from_its_valid_from_date_until_a_newer_one():
    rows = [row("AAA", "BBB", "2", 5), row("AAA", "BBB", "3", 10)]
    assert look(rows, day=4) is None
    assert look(rows, day=5) == Decimal("2")
    assert look(rows, day=9) == Decimal("2")
    assert look(rows, day=10) == Decimal("3")


def test_newer_of_direct_and_inverse_wins():
    rows = [row("AAA", "BBB", "2", 5), row("BBB", "AAA", "0.25", 10)]
    assert look(rows) == Decimal("4")
    assert look(rows, day=9) == Decimal("2")


def test_same_date_direct_wins():
    rows = [row("BBB", "AAA", "0.25", 5), row("AAA", "BBB", "2", 5)]
    assert look(rows) == Decimal("2")


def test_household_beats_global_even_when_older():
    rows = [row("AAA", "BBB", "2", 5), row("AAA", "BBB", "9", 10, household=False)]
    assert look(rows) == Decimal("2")
    assert look([rows[1]]) == Decimal("9")


def test_bridges_through_base_currency():
    rows = [row("AAA", "XXX", "10", 5), row("BBB", "XXX", "5", 5)]
    assert look(rows, bridge="XXX") == Decimal("2")
    assert look(rows, bridge=None) is None
    assert look(rows[:1], bridge="XXX") is None
