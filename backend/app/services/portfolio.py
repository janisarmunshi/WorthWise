"""Holdings arithmetic: units and cost by first-in-first-out, realised gains, and XIRR.

Trades are replayed oldest first. A buy adds a lot (units and what they cost); a sell takes units
from the oldest lots, so the cost removed from the books and the gain realised are the same
numbers the capital gains summary shows. A bonus or split adds units at no cost, spreading the
cost of the lots over the new units.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)
CENT = Decimal("0.01")
UNIT = Decimal("0.00000001")

BUY, SELL, DIVIDEND, BONUS, INTEREST = "buy", "sell", "dividend", "bonus", "interest"
TRADE_TYPES = (BUY, SELL, DIVIDEND, BONUS, INTEREST)
# the order trades of one day replay in: a deposit's interest lands before the closing sale that takes it all out
SAME_DAY = (BUY, INTEREST, SELL, DIVIDEND, BONUS)


def money(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Lot:
    bought: date
    units: Decimal
    cost: Decimal  # what the units still in the lot cost in total


@dataclass(frozen=True)
class Trade:
    on: date
    kind: str
    units: Decimal = ZERO
    amount: Decimal = ZERO  # cost of a buy, proceeds of a sell, cash of a dividend


@dataclass(frozen=True)
class Realised:
    sold: date
    units: Decimal
    proceeds: Decimal
    cost: Decimal
    gain: Decimal
    days_held: int  # of the oldest lot touched, which sets the tax treatment


@dataclass
class State:
    lots: list[Lot] = field(default_factory=list)
    realised: list[Realised] = field(default_factory=list)
    income: Decimal = ZERO  # dividends and interest received
    flows: list[tuple[date, Decimal]] = field(default_factory=list)  # money in (+) and out (-) of your pocket

    @property
    def units(self) -> Decimal:
        return sum((lot.units for lot in self.lots), ZERO)

    @property
    def cost(self) -> Decimal:
        return money(sum((lot.cost for lot in self.lots), ZERO))

    @property
    def realised_gain(self) -> Decimal:
        return sum((r.gain for r in self.realised), ZERO)


class TradeError(ValueError):
    pass


def apply(state: State, t: Trade) -> Realised | None:
    """Apply one trade to the state; returns the realised gain of a sell."""
    if t.kind == BUY:
        if t.units <= 0 or t.amount < 0:
            raise TradeError("a purchase needs units and an amount")
        state.lots.append(Lot(t.on, t.units, t.amount))
        state.flows.append((t.on, -t.amount))
        return None
    if t.kind == DIVIDEND:
        if t.amount <= 0:
            raise TradeError("enter the amount received")
        state.income += t.amount
        state.flows.append((t.on, t.amount))
        return None
    if t.kind == BONUS:
        if t.units <= 0 or not state.lots:
            raise TradeError("a bonus or split needs units and an existing holding")
        # the cost is unchanged, shared over more units: add the units to the oldest lot's share
        state.lots[0].units += t.units
        return None
    if t.kind == INTEREST:
        # a deposit's confirmed interest: one unit is one unit of currency, so the units and the cost grow
        # together, and no money reaches your pocket. A negative figure takes it back from the oldest lots.
        if t.amount == 0:
            raise TradeError("enter the interest")
        if t.amount > 0:
            state.lots.append(Lot(t.on, t.amount, t.amount))
            state.income += t.amount
            return None
        need = -t.amount
        if need > state.units + UNIT:
            raise TradeError(f"cannot take off {need}: only {state.units} held")
        while need > UNIT and state.lots:
            lot = state.lots[0]
            take = min(need, lot.units)
            lot.cost -= lot.cost * take / lot.units if lot.units else ZERO
            lot.units -= take
            need -= take
            if lot.units <= UNIT:
                state.lots.pop(0)
        state.income += t.amount
        return None
    if t.kind == SELL:
        if t.units <= 0 or t.amount < 0:
            raise TradeError("a sale needs units and the proceeds")
        if t.units > state.units + UNIT:
            raise TradeError(f"cannot sell {t.units}: only {state.units} held")
        need, cost, oldest = t.units, ZERO, None
        while need > UNIT and state.lots:
            lot = state.lots[0]
            oldest = oldest or lot.bought
            take = min(need, lot.units)
            share = lot.cost * take / lot.units if lot.units else ZERO
            cost += share
            lot.units -= take
            lot.cost -= share
            need -= take
            if lot.units <= UNIT:
                state.lots.pop(0)
        r = Realised(t.on, t.units, t.amount, money(cost), money(t.amount - cost), (t.on - (oldest or t.on)).days)
        state.realised.append(r)
        state.flows.append((t.on, t.amount))
        return r
    raise TradeError(f"unknown kind: {t.kind}")


def replay(trades: list[Trade]) -> State:
    state = State()
    for t in sorted(trades, key=lambda x: (x.on, SAME_DAY.index(x.kind) if x.kind in SAME_DAY else 9)):
        apply(state, t)
    return state


def xirr(flows: list[tuple[date, Decimal]], *, guess: float = 0.1) -> float | None:
    """The yearly rate that makes the dated cash flows add up to zero; None when there is none.

    Needs at least one flow in each direction. Solved by bisection (steady, no starting-point luck).
    """
    items = [(d, float(a)) for d, a in flows if a != 0]
    if not items or not any(a > 0 for _, a in items) or not any(a < 0 for _, a in items):
        return None
    start = min(d for d, _ in items)

    def npv(rate: float) -> float:
        return sum(a / (1 + rate) ** ((d - start).days / 365.0) for d, a in items)

    low, high = -0.9999, 1.0
    f_low = npv(low)
    while npv(high) * f_low > 0 and high < 1e6:
        high *= 2
    if npv(high) * f_low > 0:
        return None
    for _ in range(200):
        mid = (low + high) / 2
        f_mid = npv(mid)
        if abs(f_mid) < 1e-9:
            return mid
        if f_mid * f_low < 0:
            high = mid
        else:
            low, f_low = mid, f_mid
    return (low + high) / 2


def market_value(units: Decimal, price: Decimal | None) -> Decimal | None:
    return None if price is None else money(units * price)


def depreciated(price: Decimal, since: date, on: date, rate_percent: Decimal) -> Decimal:
    """What something worth ``price`` on ``since`` is estimated to be worth on ``on``, losing
    ``rate_percent`` of its value each year (reducing balance)."""
    days = (on - since).days
    if days <= 0 or rate_percent <= 0:
        return price
    keep = 1.0 - float(rate_percent) / 100.0
    if keep <= 0:
        return ZERO
    return Decimal(str(float(price) * keep ** (days / 365.25))).quantize(UNIT, rounding=ROUND_HALF_UP)


def benchmark_value(flows: list[tuple[date, Decimal]], on: date, rate_percent: Decimal) -> Decimal:
    """What the same money would be worth on ``on`` had it earned ``rate_percent`` a year.

    ``flows`` are from your pocket's side, as in ``State.flows``: a purchase is negative (money put
    in), a sale or a dividend positive (money taken out). Only flows up to ``on`` count.
    """
    growth = 1.0 + float(rate_percent) / 100.0
    total = 0.0
    for d, a in flows:
        if d <= on:
            total += -float(a) * growth ** ((on - d).days / 365.25)
    return money(Decimal(str(total)))


def month_ends(start: date, end: date) -> list[date]:
    """The last day of each month from ``start``'s month to ``end``'s, with ``end`` itself last."""
    out: list[date] = []
    y, m = start.year, start.month
    while (y, m) < (end.year, end.month):
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        out.append(date(ny, nm, 1).fromordinal(date(ny, nm, 1).toordinal() - 1))
        y, m = ny, nm
    out.append(end)
    return out
