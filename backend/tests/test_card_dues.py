"""Which statement a card payment pays, and when card payments fall due."""
from datetime import date

from app.services.card_dues import due_dates_near, statement_date_for


def test_statement_before_due():
    assert statement_date_for(date(2027, 1, 5), 20) == date(2026, 12, 20)
    assert statement_date_for(date(2027, 1, 5), 3) == date(2027, 1, 3)
    assert statement_date_for(date(2027, 3, 5), 31) == date(2027, 2, 28)
    assert statement_date_for(date(2027, 1, 5), 5) == date(2026, 12, 5)  # never the due day itself


def test_due_dates_clamp_to_month_end():
    assert due_dates_near(31, date(2027, 2, 20), date(2027, 2, 28)) == [date(2027, 2, 28)]
    # the 7 days before the window count too, for payments still unpaid
    assert due_dates_near(5, date(2027, 1, 10), date(2027, 1, 13)) == [date(2027, 1, 5)]
    assert due_dates_near(5, date(2027, 1, 13), date(2027, 1, 16)) == []
