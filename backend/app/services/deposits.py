"""Fixed and recurring deposit schedule and interest arithmetic (pure, no DB)."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.services.portfolio import money
from app.services.recurrence import occurrence

PERIOD_MONTHS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12}
_PAID_STEP = {"paid_monthly": 1, "paid_quarterly": 3}


@dataclass(frozen=True)
class Terms:
    kind: str
    start: date
    maturity: date
    rate: Decimal  # percent per year
    compounding: str
    interest_mode: str
    instalment: Decimal | None


@dataclass(frozen=True)
class Planned:
    kind: str
    due: date
    expected: Decimal


def accrued(balance: Decimal, rate: Decimal, since: date, on: date) -> Decimal:
    if on <= since:
        return Decimal("0")
    return money(balance * rate / 100 * (on - since).days / 365)


def _dates(start: date, step: int, after: date, before: date) -> list[date]:
    out, i = [], 1
    while True:
        d = occurrence(start, "monthly", step, i)
        if d >= before:
            return out
        if d > after:
            out.append(d)
        i += 1


def plan_events(t: Terms, from_date: date, balance: Decimal, principal: Decimal, skipped: frozenset[date] = frozenset()) -> list[Planned]:
    """The events after ``from_date``; instalments dated in ``skipped`` were never paid, so they add nothing."""
    if from_date >= t.maturity:
        return []
    kept = t.interest_mode == "kept"
    step = PERIOD_MONTHS[t.compounding] if kept else _PAID_STEP[t.interest_mode]
    interest_dates = _dates(t.start, step, from_date, t.maturity)
    instalment_dates = (
        [k for k in _dates(t.start, 1, from_date, t.maturity) if k not in skipped] if t.kind == "recurring_deposit" and t.instalment else []
    )
    ends = interest_dates + [t.maturity]
    # the schedule's own dates, counted from the start: one step between two of them is a full period even when
    # month ends make it look uneven (31 Jan, 30 Apr, 31 Jul)
    anchored: dict[date, int] = {}
    i = 0
    while (a := occurrence(t.start, "monthly", step, i)) <= t.maturity:
        anchored[a] = i
        i += 1

    events: list[Planned] = []
    held = balance if kept else principal  # base the interest is earned on
    p = from_date
    for d in ends:
        inside = [k for k in instalment_dates if p < k <= d]
        if d == t.maturity:
            inside = [k for k in inside if k < d]
        if p in anchored and anchored.get(d) == anchored[p] + 1:
            interest = money(held * t.rate / 100 * step / 12)
        else:
            interest = accrued(held, t.rate, p, d)
        for k in inside:
            interest += accrued(t.instalment, t.rate, k, d)
        for k in inside:
            events.append(Planned("instalment", k, t.instalment))
        held += (t.instalment or Decimal("0")) * len(inside)
        if d == t.maturity:
            events.append(Planned("maturity", d, money(held + interest)))
        else:
            events.append(Planned("interest", d, interest))
            if kept:
                held += interest
        p = d
    events.sort(key=lambda e: (e.due, e.kind != "instalment", e.kind == "maturity"))
    return events
