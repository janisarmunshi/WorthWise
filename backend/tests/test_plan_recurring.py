"""How recurring entries turn into a month's projected amount per category (pure)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.services.plan import next_period, period_bounds, period_of, recurring_month_amounts

SALARY = uuid.uuid4()   # income category
FOOD = uuid.uuid4()     # expense category
BANK = uuid.uuid4()     # not a category
KINDS = {SALARY: "income", FOOD: "expense"}


def entry(start, frequency="monthly", amount="100", account=FOOD, direction="debit", **kw):
    other = "credit" if direction == "debit" else "debit"
    fields = dict(
        active=True, start_date=start, frequency=frequency, interval=1, end_date=None, max_count=None,
        currency="GHS", lines=[
            {"account_id": str(account), "direction": direction, "amount": amount},
            {"account_id": str(BANK), "direction": other, "amount": amount},
        ],
    )
    fields.update(kw)
    return SimpleNamespace(**fields)


def amounts(entries, period, rate=lambda a, b: None, currency="GHS"):
    return recurring_month_amounts(entries, period, currency=currency, rate=rate, kinds=KINDS)


def test_period_helpers():
    assert period_bounds("2027-02") == (date(2027, 2, 1), date(2027, 2, 28))
    assert next_period("2026-12") == "2027-01"
    assert period_of(date(2027, 3, 9)) == "2027-03"


def test_recurring_occurrences_in_month():
    salary = entry(date(2026, 11, 15), amount="1500", account=SALARY, direction="credit")
    assert amounts([salary], "2027-01") == ({SALARY: Decimal("1500")}, set())
    weekly = entry(date(2027, 1, 1), frequency="weekly")  # Fridays: 1, 8, 15, 22, 29
    assert amounts([weekly], "2027-01")[0] == {FOOD: Decimal("500")}
    assert amounts([weekly], "2027-02")[0] == {FOOD: Decimal("400")}
    assert amounts([entry(date(2027, 1, 20), frequency="weekly")], "2027-01")[0] == {FOOD: Decimal("200")}
    ended = entry(date(2027, 1, 1), frequency="weekly", end_date=date(2027, 1, 10))
    assert amounts([ended], "2027-01")[0] == {FOOD: Decimal("200")}
    counted = entry(date(2026, 12, 25), frequency="weekly", max_count=2)  # 25 Dec, 1 Jan
    assert amounts([counted], "2027-01")[0] == {FOOD: Decimal("100")}
    assert amounts([entry(date(2027, 2, 1))], "2027-01")[0] == {}


def test_variable_and_inactive_entries():
    found, skipped = amounts([entry(date(2027, 1, 5), amount=None)], "2027-01")
    assert found == {} and skipped == {FOOD}
    assert amounts([entry(date(2027, 1, 5), active=False)], "2027-01") == ({}, set())


def test_refund_line_reduces_the_category():
    refund = entry(date(2027, 1, 5), amount="30", direction="credit")  # money back to food
    assert amounts([entry(date(2027, 1, 3)), refund], "2027-01")[0] == {FOOD: Decimal("70")}


def test_foreign_recurring_without_rate_falls_back():
    usd = entry(date(2027, 1, 5), currency="USD")
    assert amounts([usd], "2027-01") == ({}, {FOOD})
    found, skipped = amounts([usd], "2027-01", rate=lambda a, b: Decimal("15") if (a, b) == ("USD", "GHS") else None)
    assert found == {FOOD: Decimal("1500")} and skipped == set()
