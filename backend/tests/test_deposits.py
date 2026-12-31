from datetime import date
from decimal import Decimal as D
from app.services.deposits import Terms, plan_events, accrued

FD = Terms("fixed_deposit", date(2026,1,1), date(2027,1,1), D("7.2"), "quarterly", "kept", None)

def test_fd_kept_quarterly_compounds_and_matures():
    ev = plan_events(FD, date(2026,1,1), D("100000"), D("100000"))
    assert [(e.kind, e.due, e.expected) for e in ev] == [
        ("interest", date(2026,4,1), D("1800.00")), ("interest", date(2026,7,1), D("1832.40")),
        ("interest", date(2026,10,1), D("1865.38")), ("maturity", date(2027,1,1), D("107396.74"))]

def test_fd_paid_quarterly_pays_on_principal_and_returns_it_at_maturity():
    t = Terms("fixed_deposit", date(2026,1,1), date(2026,7,1), D("7.2"), "quarterly", "paid_quarterly", None)
    ev = plan_events(t, date(2026,1,1), D("100000"), D("100000"))
    assert [(e.kind, e.expected) for e in ev] == [("interest", D("1800.00")), ("maturity", D("101800.00"))]

def test_rd_instalments_earn_pro_rata_inside_the_quarter():
    t = Terms("recurring_deposit", date(2026,1,1), date(2026,7,1), D("6"), "quarterly", "kept", D("1000"))
    ev = plan_events(t, date(2026,1,1), D("1000"), D("1000"))
    assert [(e.kind, e.due) for e in ev][:4] == [("instalment", date(2026,2,1)), ("instalment", date(2026,3,1)),
        ("instalment", date(2026,4,1)), ("interest", date(2026,4,1))]
    assert next(e for e in ev if e.kind == "interest").expected == D("29.80")
    assert (ev[-1].kind, ev[-1].due, ev[-1].expected) == ("maturity", date(2026,7,1), D("6105.21"))

def test_a_running_deposit_starts_with_a_stub_from_today():
    ev = plan_events(FD, date(2026,5,1), D("101800"), D("100000"))
    assert ev[0].due == date(2026,7,1) and ev[0].expected == D("1224.95")  # 101800 × 7.2% × 61/365

def test_accrued_is_simple_interest_by_days():
    assert accrued(D("100000"), D("7.3"), date(2026,1,1), date(2026,1,11)) == D("200.00")
    assert accrued(D("100000"), D("7.3"), date(2026,1,11), date(2026,1,1)) == D("0")

def test_nothing_is_planned_on_or_after_maturity():
    assert plan_events(FD, date(2027,1,1), D("100000"), D("100000")) == []
    assert plan_events(FD, date(2027,2,1), D("100000"), D("100000")) == []

def test_skipped_instalments_are_left_out_of_balance_and_interest():
    t = Terms("recurring_deposit", date(2026,1,1), date(2026,7,1), D("6"), "quarterly", "kept", D("1000"))
    full = plan_events(t, date(2026,1,1), D("1000"), D("1000"))
    ev = plan_events(t, date(2026,1,1), D("1000"), D("1000"), skipped=frozenset({date(2026,2,1)}))
    assert ("instalment", date(2026,2,1)) not in [(e.kind, e.due) for e in ev]
    assert next(e for e in ev if e.kind == "interest").expected == D("20.10")  # 15.00 on the first 1000 + 5.10 on March's
    assert full[-1].expected - ev[-1].expected > D("1000")  # the skipped 1000 and the interest it would have earned


def test_a_month_end_start_earns_full_quarters_like_any_other_day():
    t = Terms("fixed_deposit", date(2026,1,31), date(2027,1,31), D("7.2"), "quarterly", "kept", None)
    ev = plan_events(t, date(2026,1,31), D("100000"), D("100000"))
    assert [(e.kind, e.due, e.expected) for e in ev] == [
        ("interest", date(2026,4,30), D("1800.00")), ("interest", date(2026,7,31), D("1832.40")),
        ("interest", date(2026,10,31), D("1865.38")), ("maturity", date(2027,1,31), D("107396.74"))]
