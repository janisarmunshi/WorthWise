"""Holdings arithmetic: FIFO cost, realised gains, XIRR."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.portfolio import BONUS, BUY, DIVIDEND, INTEREST, SELL, Trade, TradeError, replay, xirr

D = Decimal


def t(on, kind, units="0", amount="0"):
    return Trade(on, kind, D(units), D(amount))


def test_a_sale_takes_the_oldest_units_first():
    s = replay([t(date(2025, 1, 10), BUY, "10", "1000"), t(date(2025, 6, 10), BUY, "10", "1500"), t(date(2026, 2, 1), SELL, "15", "2400")])
    assert s.units == 5 and s.cost == D("750.00")  # 5 of the second lot left, at 150 each
    [r] = s.realised
    assert r.cost == D("1750.00") and r.gain == D("650.00") and r.days_held == (date(2026, 2, 1) - date(2025, 1, 10)).days


def test_dividends_are_income_and_bonus_units_cost_nothing():
    s = replay([t(date(2025, 1, 1), BUY, "100", "5000"), t(date(2025, 3, 1), DIVIDEND, amount="200"), t(date(2025, 4, 1), BONUS, "100")])
    assert s.units == 200 and s.cost == D("5000.00") and s.income == D("200")
    sold = replay([t(date(2025, 1, 1), BUY, "100", "5000"), t(date(2025, 4, 1), BONUS, "100"), t(date(2025, 5, 1), SELL, "50", "1500")])
    assert sold.realised[0].cost == D("1250.00") and sold.realised[0].gain == D("250.00")


def test_selling_more_than_held_or_nothing_is_refused():
    with pytest.raises(TradeError, match="only"):
        replay([t(date(2025, 1, 1), BUY, "5", "500"), t(date(2025, 2, 1), SELL, "6", "700")])
    with pytest.raises(TradeError):
        replay([t(date(2025, 1, 1), BUY, "0", "500")])
    with pytest.raises(TradeError):
        replay([t(date(2025, 1, 1), DIVIDEND, amount="0")])


def test_trades_on_one_day_are_applied_buy_first():
    s = replay([t(date(2025, 1, 5), SELL, "5", "600"), t(date(2025, 1, 5), BUY, "5", "500")])
    assert s.units == 0 and s.realised[0].gain == D("100.00")


def test_xirr_matches_a_simple_year():
    assert xirr([(date(2025, 1, 1), D("-1000")), (date(2026, 1, 1), D("1100"))]) == pytest.approx(0.10, abs=1e-4)
    assert xirr([(date(2025, 1, 1), D("-1000")), (date(2025, 7, 2), D("-1000")), (date(2026, 1, 1), D("2300"))]) == pytest.approx(0.2029, abs=1e-3)
    assert xirr([(date(2025, 1, 1), D("-1000")), (date(2026, 1, 1), D("500"))]) == pytest.approx(-0.5, abs=1e-4)


def test_xirr_needs_money_both_ways():
    assert xirr([(date(2025, 1, 1), D("-1000"))]) is None
    assert xirr([]) is None
    assert xirr([(date(2025, 1, 1), D("1000")), (date(2026, 1, 1), D("1000"))]) is None


def test_interest_adds_units_and_cost_without_a_cash_flow():
    d = date(2025, 1, 1)
    s = replay([t(d, BUY, "1000", "1000"), t(date(2025, 4, 1), INTEREST, amount="18")])
    assert s.units == 1018 and s.cost == D("1018.00") and s.income == D("18")
    assert s.flows == [(d, D("-1000"))]


def test_negative_interest_takes_cost_off_without_a_gain():
    s = replay([t(date(2025, 1, 1), BUY, "1000", "1000"), t(date(2025, 4, 1), INTEREST, amount="18"), t(date(2025, 5, 1), INTEREST, amount="-10")])
    assert s.units == 1008 and s.cost == D("1008.00") and s.realised == [] and s.income == D("8")


def test_selling_a_deposit_at_its_cost_realises_nothing():
    s = replay([t(date(2025, 1, 1), BUY, "1000", "1000"), t(date(2025, 4, 1), INTEREST, amount="18"), t(date(2025, 5, 1), INTEREST, amount="-10"), t(date(2025, 6, 1), SELL, "1008", "1008")])
    assert s.realised[0].gain == D("0.00")
