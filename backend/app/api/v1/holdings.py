"""Investments and assets: holdings, trades, prices, the portfolio and a capital gains summary."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.deps import RequestContext, require_permission
from app.models.account import Account
from app.models.enums import AccountType, NormalBalance, TransactionStatus
from app.models.holding import Holding, HoldingPrice, HoldingTrade
from app.models.project import Project
from app.schemas.holding import (
    GainRow, GainsReport, HoldingDetail, HoldingIn, HoldingRead, KindShare, Portfolio, PriceIn,
    PriceRead, TradeIn, TradeRead,
)
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.account_codes import next_child_code
from app.services.currencies import assert_known_currency, household_currency
from app.services.portfolio import State, Trade, TradeError, apply, market_value, money, replay, xirr
from app.services.rates import load_rate_book

router = APIRouter(tags=["holdings"])

# where each kind's ledger account goes: investments, or fixed assets for things you keep
PARENT = {
    "stock": "1200", "mutual_fund": "1200", "bond": "1200", "crypto": "1200", "fixed_deposit": "1200",
    "retirement": "1200", "gold": "1400", "property": "1400", "vehicle": "1400", "other": "1400",
}
GAINS_ACCOUNT = "Realised gains and losses"
INCOME_ACCOUNT = "Dividends and interest"


def _today() -> date:
    return date.today()


def _422(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


async def _get(ctx: RequestContext, holding_id: uuid.UUID) -> Holding:
    h = (await ctx.db.execute(select(Holding).where(Holding.id == holding_id, Holding.household_id == ctx.household_id))).scalar_one_or_none()
    if h is None or not ctx.can_access_project(h.project_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="holding not found")
    return h


async def _trades(ctx: RequestContext, holding: Holding) -> list[HoldingTrade]:
    return list((await ctx.db.execute(select(HoldingTrade).where(HoldingTrade.holding_id == holding.id).order_by(HoldingTrade.on, HoldingTrade.created_at))).scalars())


async def _prices(ctx: RequestContext, holding: Holding) -> list[HoldingPrice]:
    return list((await ctx.db.execute(select(HoldingPrice).where(HoldingPrice.holding_id == holding.id).order_by(HoldingPrice.as_of.desc(), HoldingPrice.created_at.desc()))).scalars())


def _state(trades: list[HoldingTrade]) -> State:
    return replay([Trade(t.on, t.kind, Decimal(t.units), Decimal(t.amount)) for t in trades])


def _summary(h: Holding, trades: list[HoldingTrade], prices: list[HoldingPrice], as_of: date) -> HoldingRead:
    state = _state([t for t in trades if t.on <= as_of])
    latest = next((p for p in prices if p.as_of <= as_of), None)
    value = market_value(state.units, Decimal(latest.price)) if latest else None
    flows = list(state.flows)
    if value is not None and state.units > 0:
        flows.append((as_of, value))
    rate = xirr(flows)
    return HoldingRead(
        id=h.id, name=h.name, kind=h.kind, project_id=h.project_id, account_id=h.account_id, currency=h.currency,
        symbol=h.symbol, notes=h.notes, units=state.units, cost=state.cost,
        price=Decimal(latest.price) if latest else None, price_date=latest.as_of if latest else None,
        market_value=value, unrealised=money(value - state.cost) if value is not None else None,
        realised=money(state.realised_gain), income=money(state.income), xirr=rate,
    )


async def _account(ctx: RequestContext, name: str, parent_code: str, type_: AccountType, normal: NormalBalance, *, currency: str | None) -> Account:
    """The household's account of this name under the parent, made when it is not there yet."""
    accounts = list((await ctx.db.execute(select(Account).where(Account.household_id == ctx.household_id))).scalars())
    parent = next((a for a in accounts if a.code == parent_code), None)
    if parent is None:
        raise _422(f"the chart has no account {parent_code}; add it, or restore the standard chart")
    found = next((a for a in accounts if a.parent_account_id == parent.id and a.name == name and a.is_active), None)
    if found is not None:
        return found
    code = next_child_code(parent.code, {a.code for a in accounts})
    account = Account(household_id=ctx.household_id, code=code, name=name, type=parent.type, normal_balance=parent.normal_balance, parent_account_id=parent.id, currency=currency)
    ctx.db.add(account)
    await ctx.db.flush()
    return account


@router.post("/holdings", response_model=HoldingRead, status_code=status.HTTP_201_CREATED)
async def create_holding(payload: HoldingIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingRead:
    project = (await ctx.db.execute(select(Project).where(Project.id == payload.project_id, Project.household_id == ctx.household_id, Project.deleted_at.is_(None)))).scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="invalid project")
    ctx.require_project_write(project.id)
    currency = await assert_known_currency(ctx.db, payload.currency)
    account = await _account(ctx, payload.name, PARENT[payload.kind], AccountType.asset, NormalBalance.debit, currency=currency)
    h = Holding(household_id=ctx.household_id, project_id=project.id, account_id=account.id, name=payload.name, kind=payload.kind, currency=currency, symbol=payload.symbol, notes=payload.notes, created_by=ctx.user.id)
    ctx.db.add(h)
    await ctx.db.flush()
    return _summary(h, [], [], _today())


@router.get("/holdings", response_model=list[HoldingRead])
async def list_holdings(as_of: date | None = None, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> list[HoldingRead]:
    when = as_of or _today()
    out = []
    for h in (await ctx.db.execute(select(Holding).where(Holding.household_id == ctx.household_id).order_by(Holding.name))).scalars():
        if ctx.can_access_project(h.project_id):
            out.append(_summary(h, await _trades(ctx, h), await _prices(ctx, h), when))
    return out


async def _detail(ctx: RequestContext, h: Holding) -> HoldingDetail:
    trades, prices = await _trades(ctx, h), await _prices(ctx, h)
    base = _summary(h, trades, prices, _today())
    gains: dict[uuid.UUID, Decimal] = {}
    state = State()
    for t in sorted(trades, key=lambda x: (x.on, x.created_at)):
        r = apply(state, Trade(t.on, t.kind, Decimal(t.units), Decimal(t.amount)))
        if r is not None:
            gains[t.id] = r.gain
    return HoldingDetail(
        **base.model_dump(),
        trades=[TradeRead(id=t.id, on=t.on, kind=t.kind, units=t.units, amount=t.amount, note=t.note, transaction_id=t.transaction_id, gain=gains.get(t.id)) for t in reversed(trades)],
        prices=[PriceRead(id=p.id, as_of=p.as_of, price=p.price) for p in prices],
    )


@router.get("/holdings/{holding_id}", response_model=HoldingDetail)
async def get_holding(holding_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    return await _detail(ctx, await _get(ctx, holding_id))


@router.post("/holdings/{holding_id}/trades", response_model=HoldingDetail, status_code=status.HTTP_201_CREATED)
async def add_trade(holding_id: uuid.UUID, payload: TradeIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    from app.api.v1.transactions import create_transaction

    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    if not ctx.sees_full_amounts(h.project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="investments need access to the full amounts of the project")
    trades = await _trades(ctx, h)
    if trades and payload.on < max(t.on for t in trades):
        raise _422("enter trades in date order: this one is dated before the last trade, which would change gains already posted")
    state = _state(trades)
    kind = payload.kind
    if kind in ("buy", "sell", "dividend") and payload.pay_account_id is None:
        raise _422("choose the account the money leaves or arrives in")
    try:
        realised = apply(state, Trade(payload.on, kind, payload.units, payload.amount))
    except TradeError as exc:
        raise _422(str(exc)) from exc

    lines: list[TransactionLineInput] = []
    D, C = "debit", "credit"
    pay = payload.pay_account_id
    if kind == "buy":
        lines = [TransactionLineInput(account_id=h.account_id, direction=D, amount=payload.amount), TransactionLineInput(account_id=pay, direction=C, amount=payload.amount)]
        description = f"Bought {payload.units} {h.name}"
    elif kind == "sell":
        assert realised is not None
        gains = await _account(ctx, GAINS_ACCOUNT, "4300", AccountType.income, NormalBalance.credit, currency=None)
        lines = [TransactionLineInput(account_id=pay, direction=D, amount=payload.amount), TransactionLineInput(account_id=h.account_id, direction=C, amount=realised.cost)]
        if realised.gain > 0:
            lines.append(TransactionLineInput(account_id=gains.id, direction=C, amount=realised.gain))
        elif realised.gain < 0:
            lines.append(TransactionLineInput(account_id=gains.id, direction=D, amount=-realised.gain))
        description = f"Sold {payload.units} {h.name}"
    elif kind == "dividend":
        income = await _account(ctx, INCOME_ACCOUNT, "4300", AccountType.income, NormalBalance.credit, currency=None)
        lines = [TransactionLineInput(account_id=pay, direction=D, amount=payload.amount), TransactionLineInput(account_id=income.id, direction=C, amount=payload.amount)]
        description = f"Dividend or interest: {h.name}"
    else:
        description = ""
    txn_id = None
    if lines:
        made = await create_transaction(
            TransactionCreate(project_id=h.project_id, date=payload.on, currency=h.currency, status=TransactionStatus.posted, description=description, notes=payload.note, lines=lines),
            ctx,
        )
        txn_id = made.id
    ctx.db.add(HoldingTrade(household_id=ctx.household_id, holding_id=h.id, on=payload.on, kind=kind, units=payload.units, amount=payload.amount, note=payload.note, transaction_id=txn_id))
    await ctx.db.flush()
    return await _detail(ctx, h)


@router.post("/holdings/{holding_id}/prices", response_model=HoldingDetail, status_code=status.HTTP_201_CREATED)
async def add_price(holding_id: uuid.UUID, payload: PriceIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    same = (await ctx.db.execute(select(HoldingPrice).where(HoldingPrice.holding_id == h.id, HoldingPrice.as_of == payload.as_of))).scalar_one_or_none()
    if same is not None:
        same.price = payload.price  # one price a day: a second entry corrects the first
    else:
        ctx.db.add(HoldingPrice(household_id=ctx.household_id, holding_id=h.id, as_of=payload.as_of, price=payload.price))
    await ctx.db.flush()
    return await _detail(ctx, h)


@router.delete("/holdings/{holding_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_holding(holding_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> Response:
    """Remove a holding that has no trades. One with trades keeps its history in the books."""
    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    if await _trades(ctx, h):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this holding has trades; its entries stay in your books")
    await ctx.db.delete(h)
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/portfolio", response_model=Portfolio)
async def portfolio(as_of: date | None = None, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> Portfolio:
    """Everything you hold, in the organisation's currency (holdings in others use the rates you keep)."""
    when = as_of or _today()
    target = await household_currency(ctx.db, ctx.household_id)
    book = await load_rate_book(ctx.db, ctx.household_id)
    value = cost = unreal = real = income = Decimal(0)
    by_kind: dict[str, Decimal] = {}
    unpriced: list[str] = []
    missing: set[str] = set()
    flows: list[tuple[date, Decimal]] = []
    for h in (await ctx.db.execute(select(Holding).where(Holding.household_id == ctx.household_id))).scalars():
        if not ctx.can_access_project(h.project_id):
            continue
        trades, prices = await _trades(ctx, h), await _prices(ctx, h)
        s = _summary(h, trades, prices, when)
        if h.currency != target:
            rate = book.lookup(h.currency, target, when)
            if rate is None:
                missing.add(f"{h.currency} to {target}")
                continue
        else:
            rate = Decimal(1)
        real += money(s.realised * rate)
        income += money(s.income * rate)
        if s.units > 0 and s.market_value is None:
            unpriced.append(h.name)
            continue
        if s.market_value is not None:
            mv = money(s.market_value * rate)
            value += mv
            cost += money(s.cost * rate)
            unreal += mv - money(s.cost * rate)
            by_kind[h.kind] = by_kind.get(h.kind, Decimal(0)) + mv
        state = _state([t for t in trades if t.on <= when])
        flows += [(d, money(a * rate)) for d, a in state.flows]
        if s.market_value is not None and s.units > 0:
            flows.append((when, money(s.market_value * rate)))
    return Portfolio(
        currency=target, as_of=when, value=money(value), cost=money(cost), unrealised=money(unreal), realised=money(real),
        income=money(income), xirr=xirr(flows),
        allocation=sorted([KindShare(kind=k, value=money(v), percent=float(v / value * 100) if value else 0.0) for k, v in by_kind.items()], key=lambda x: -x.value),
        unpriced=unpriced, missing_rates=sorted(missing),
    )


@router.get("/portfolio/gains", response_model=GainsReport)
async def gains(
    date_from: date | None = None, date_to: date | None = None, long_term_days: int = Query(default=365, ge=1, le=3650),
    ctx: RequestContext = Depends(require_permission("transaction.create")),
) -> GainsReport:
    """Realised gains and losses on sales in the period, split into short and long term by how long the units were held."""
    end = date_to or _today()
    rows: list[GainRow] = []
    for h in (await ctx.db.execute(select(Holding).where(Holding.household_id == ctx.household_id).order_by(Holding.name))).scalars():
        if not ctx.can_access_project(h.project_id):
            continue
        for r in _state(await _trades(ctx, h)).realised:
            if (date_from and r.sold < date_from) or r.sold > end:
                continue
            rows.append(GainRow(holding=h.name, kind=h.kind, sold=r.sold, units=r.units, proceeds=r.proceeds, cost=r.cost, gain=r.gain, days_held=r.days_held, term="long" if r.days_held >= long_term_days else "short", currency=h.currency))
    rows.sort(key=lambda r: (r.sold, r.holding))
    return GainsReport(
        date_from=date_from, date_to=end, long_term_days=long_term_days, rows=rows,
        short_total=sum((r.gain for r in rows if r.term == "short"), Decimal(0)), long_total=sum((r.gain for r in rows if r.term == "long"), Decimal(0)),
    )
