"""Conversion rules of the reporting engine (design 7.3 and 14)."""

import uuid
from datetime import date
from decimal import Decimal

from app.services.rates import RateBook, RateRow
from app.services.reporting.values import Converter, LedgerRow

D = Decimal
DAY = date(2026, 3, 5)


def book(*pairs):
    return RateBook(
        [RateRow(b, q, D(r), date(2026, 3, 1), True) for b, q, r in pairs], bridge=None
    )


def row(amount="100", currency="GHS", project_currency="USD", project_rate=None):
    return LedgerRow(
        account_id=uuid.uuid4(), project_id=uuid.uuid4(), currency=currency,
        project_currency=project_currency, date=DAY,
        project_rate=None if project_rate is None else D(project_rate), amount=D(amount),
    )


def converted(b, target="INR"):
    return Converter(b, target=target, mode="convert")


def test_stored_rate_beats_the_table_then_table_to_target():
    c = converted(book(("GHS", "USD", "9"), ("USD", "INR", "80")))
    assert c.movement(row(project_rate="0.1")) == D("800.0")


def test_older_entry_without_stored_rate_uses_the_table():
    c = converted(book(("GHS", "USD", "0.2"), ("USD", "INR", "80")))
    assert c.movement(row()) == D("1600.0")


def test_original_amount_when_target_is_the_entry_currency():
    c = converted(book(("USD", "GHS", "99")), target="GHS")
    assert c.movement(row(project_rate="0.1")) == D("100")
    assert c.missing == {}


def test_project_mode_and_entered_mode():
    assert Converter(book(), target=None, mode="project").movement(row(project_rate="0.1")) == D("10.0")
    assert Converter(book(), target=None, mode="entered").movement(row()) == D("100")


def test_missing_rate_returns_none_and_records_earliest_date():
    c = converted(book(("GHS", "USD", "0.1")))
    late = row()
    early = LedgerRow(**{**late.__dict__, "date": date(2026, 3, 2)})
    assert c.movement(late) is None and c.movement(early) is None
    assert c.missing == {("USD", "INR"): date(2026, 3, 2)}


def test_zero_needs_no_rate():
    c = converted(book())
    assert c.movement(row(amount="0")) == D("0")
    assert c.closing(D("0"), "GHS", "INR", DAY) == D("0")
    assert c.missing == {}


def test_closing_converts_directly_from_the_transaction_currency():
    c = converted(book(("GHS", "INR", "7")))
    assert c.closing(D("10"), "GHS", "INR", DAY) == D("70")
    assert c.closing(D("10"), "AED", "INR", DAY) is None
    assert c.missing == {("AED", "INR"): DAY}


def test_negative_amounts_stay_negative():
    c = converted(book(("USD", "INR", "80")))
    assert c.movement(row(amount="-5", currency="USD")) == D("-400")


def test_a_row_gives_each_part():
    r = row("100")
    r = LedgerRow(**{**r.__dict__, "secondary": D("30")})
    assert r.only("primary").amount == D("70") and r.only("primary").secondary == 0
    assert r.only("secondary").amount == D("30")
    assert r.only("total") is r
