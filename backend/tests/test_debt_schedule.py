from datetime import date, timedelta
from decimal import Decimal

from app.services.debt_schedule import (
    DEFAULT_LEVELS,
    Charge,
    Debt,
    Step,
    climbed_level,
    final_reached,
    next_step,
    oldest_unpaid,
)

D = Decimal


def debt(due, owed="100"):
    return Debt(owed=D(owed), due_on=due, currency="INR")


def step(
    today, due, sent=(), heads_up=True, hold=None, raised=None, paused=None, ended=None, d=None
):
    return next_step(
        d if d is not None else debt(due), today, DEFAULT_LEVELS, heads_up, hold,
        raised, paused, ended, list(sent),
    )


def test_fifo_payment_clears_oldest_first():
    charges = [Charge(date(2026, 1, 1), D(100)), Charge(date(2026, 2, 1), D(100))]
    assert oldest_unpaid(charges, D(150), 5) == (D(50), date(2026, 2, 6))


def test_opening_balance_is_oldest():
    charges = [Charge(date(2026, 3, 1), D(40)), Charge(date(2025, 12, 1), D(60))]
    assert oldest_unpaid(charges, D(0), 10) == (D(100), date(2025, 12, 11))


def test_fully_paid_has_no_due_date():
    assert oldest_unpaid([Charge(date(2026, 1, 1), D(100))], D(100), 5) == (D(0), None)


def test_heads_up_three_days_before_and_on_the_day():
    due = date(2026, 12, 20)
    assert step(date(2026, 12, 17), due) == Step(0, 1)
    sent = [(date(2026, 12, 17), 0, due)]
    assert step(date(2026, 12, 18), due, sent) is None
    assert step(date(2026, 12, 20), due, sent) == Step(0, 2)
    sent.append((date(2026, 12, 20), 0, due))
    assert step(date(2026, 12, 21), due, sent) == Step(1, 1)


def test_heads_up_never_more_than_two():
    due = date(2026, 12, 20)
    sent = [(date(2026, 12, 17), 0, due), (date(2026, 12, 19), 0, due)]
    assert step(date(2026, 12, 20), due, sent) is None


def test_no_heads_up_when_switched_off():
    assert step(date(2026, 12, 17), date(2026, 12, 20), heads_up=False) is None
    assert step(date(2026, 12, 20), date(2026, 12, 20), heads_up=False) is None


def test_friendly_from_day_one_every_seven():
    due = date(2026, 12, 1)
    assert step(date(2026, 12, 2), due) == Step(1, 1)
    sent = [(date(2026, 12, 2), 1, due)]
    assert step(date(2026, 12, 8), due, sent) is None
    assert step(date(2026, 12, 9), due, sent) == Step(1, 2)


def test_firmer_at_fifteen_goes_the_day_it_begins():
    due = date(2026, 12, 1)
    sent = [(date(2026, 12, 2), 1, due), (date(2026, 12, 9), 1, due), (date(2026, 12, 14), 1, due)]
    assert step(date(2026, 12, 15), due, sent) is None  # 14 late, Friendly, 1 day since
    assert step(date(2026, 12, 16), due, sent) == Step(2, 1)


def test_final_stops_after_four():
    due = date(2026, 12, 1)
    sent = [(due + timedelta(days=31 + 3 * i), 3, due) for i in range(4)]
    today = due + timedelta(days=60)
    assert step(today, due, sent) is None
    assert final_reached(debt(due), DEFAULT_LEVELS, sent) is True
    assert final_reached(debt(due), DEFAULT_LEVELS, sent[:3]) is False
    assert step(today, due, sent[:3]) == Step(3, 4)


def test_part_payment_lowers_the_level():
    old_due = date(2026, 1, 6)
    new_due = date(2026, 2, 6)
    today = new_due + timedelta(days=20)
    sent = [(date(2026, 2, 1) + timedelta(days=3 * i), 3, old_due) for i in range(4)]
    sent.append((today - timedelta(days=5), 2, old_due))
    assert step(today, new_due, sent) == Step(2, 1)
    assert final_reached(debt(new_due), DEFAULT_LEVELS, sent) is False


def test_hold_keeps_the_level():
    due = date(2026, 12, 1)
    today = due + timedelta(days=40)
    sent = [(today - timedelta(days=3), 1, due)]
    assert step(today, due, sent, hold=1) is None
    sent = [(today - timedelta(days=7), 1, due)]
    assert step(today, due, sent, hold=1) == Step(1, 2)


def test_raise_goes_above_climbed():
    due = date(2026, 12, 1)
    assert step(date(2026, 12, 3), due, raised=3) == Step(3, 1)


def test_raise_does_not_apply_before_due():
    due = date(2026, 12, 20)
    assert step(date(2026, 12, 15), due, raised=3) is None


def test_pause_until():
    due = date(2026, 12, 1)
    until = date(2026, 12, 10)
    assert step(date(2026, 12, 9), due, paused=until) is None
    assert step(until, due, paused=until) == Step(1, 1)


def test_one_a_day():
    due = date(2026, 12, 1)
    today = date(2026, 12, 20)
    assert step(today, due, [(today, 1, due)]) is None


def test_nothing_when_paid_or_no_due_date():
    due = date(2026, 12, 1)
    today = date(2026, 12, 20)
    assert step(today, due, d=debt(due, "0")) is None
    assert step(today, due, d=debt(due, "-5")) is None
    assert step(today, None, d=debt(None)) is None


def test_ended_for_this_due_date():
    due = date(2026, 12, 1)
    today = date(2026, 12, 20)
    assert step(today, due, ended=due) is None
    assert step(today, due, ended=date(2026, 11, 1)) == Step(2, 1)


def test_climbed_level():
    assert climbed_level(0, DEFAULT_LEVELS) is None
    assert climbed_level(1, DEFAULT_LEVELS) == 1
    assert climbed_level(14, DEFAULT_LEVELS) == 1
    assert climbed_level(15, DEFAULT_LEVELS) == 2
    assert climbed_level(30, DEFAULT_LEVELS) == 3


def test_final_limit_holds_even_if_level_drops():
    due = date(2026, 12, 1)
    sent = [(due + timedelta(days=31 + 3 * i), 3, due) for i in range(4)]
    today = date(2027, 1, 20)
    assert step(today, due, sent, hold=1) is None


def test_hold_set_before_due_caps_at_friendly():
    due = date(2026, 12, 1)
    today = due + timedelta(days=40)
    assert step(today, due, hold=0) == Step(1, 1)
