"""Investments and assets: holdings, trades, prices, the portfolio and a capital gains summary."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.services import attachments as att

from app.api.deps import RequestContext, require_any_permission, require_permission
from app.models.account import Account
from app.models.enums import AccountType, NormalBalance, TransactionStatus
from app.models.holding import DEPOSIT_KINDS, DepositEvent, Holding, HoldingDocument, HoldingPrice, HoldingTrade
from app.models.project import Project
from app.schemas.holding import (
    CloseIn, ConfirmIn, DepositRead, DepositUpcoming, DocumentRead, EventRead, GainRow, GainsReport, HistoryPoint, HoldingDetail, HoldingIn, HoldingRead, HoldingUpdate, KindShare,
    Portfolio, PortfolioHistory, PriceIn, PriceRead, RunDeposits, TradeIn, TradeRead,
)
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.account_codes import next_child_code
from app.services.deposit_posting import (
    add_terms, check_pay_account, close_deposit, confirm_event, edit_terms, figures, open_deposit, post_due_instalments, skip_event, trade_order,
)
from app.services.deposits import accrued
from app.services.currencies import assert_known_currency, household_currency
from app.services.portfolio import (
    BUY, State, Trade, TradeError, apply, benchmark_value, depreciated, market_value, money, month_ends, replay, xirr,
)
from app.services.rates import load_rate_book

router = APIRouter(tags=["holdings"])
# reading the portfolio: anyone who may enter, or view reports (viewers, nominees)
VIEW = require_any_permission("transaction.create", "report.view")

# where each kind's ledger account goes: investments, or fixed assets for things you keep
PARENT = {
    "stock": "1200", "mutual_fund": "1200", "bond": "1200", "crypto": "1200", "fixed_deposit": "1200", "recurring_deposit": "1200",
    "retirement": "1200", "gold": "1400", "property": "1400", "vehicle": "1400", "other": "1400",
}
# which kinds of holding each automatic price source can price
SOURCE_KINDS = {"amfi": ("mutual_fund",), "coingecko": ("crypto",)}
MAX_DOCUMENTS = 20
GAINS_ACCOUNT = "Realised gains and losses"
INCOME_ACCOUNT = "Dividends and interest"


def _today() -> date:
    return date.today()


def _visible(ctx: RequestContext, h: Holding) -> bool:
    """Someone who only views sees a holding where they also see the project's full amounts."""
    if not ctx.can_access_project(h.project_id):
        return False
    return ctx.has_permission("transaction.create") or ctx.sees_full_amounts(h.project_id)


def _422(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


async def _get(ctx: RequestContext, holding_id: uuid.UUID) -> Holding:
    h = (await ctx.db.execute(select(Holding).where(Holding.id == holding_id, Holding.household_id == ctx.household_id))).scalar_one_or_none()
    if h is None or not _visible(ctx, h):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="holding not found")
    return h


async def _trades(ctx: RequestContext, holding: Holding) -> list[HoldingTrade]:
    return list((await ctx.db.execute(select(HoldingTrade).where(HoldingTrade.holding_id == holding.id).order_by(HoldingTrade.on, HoldingTrade.created_at, HoldingTrade.kind == "sell"))).scalars())


async def _prices(ctx: RequestContext, holding: Holding) -> list[HoldingPrice]:
    return list((await ctx.db.execute(select(HoldingPrice).where(HoldingPrice.holding_id == holding.id).order_by(HoldingPrice.as_of.desc(), HoldingPrice.created_at.desc()))).scalars())


async def _documents(ctx: RequestContext, holding: Holding) -> list[HoldingDocument]:
    return list((await ctx.db.execute(select(HoldingDocument).where(HoldingDocument.holding_id == holding.id).order_by(HoldingDocument.created_at))).scalars())


def _check_source(h: Holding) -> None:
    """An automatic price needs a code to look up, and a source that knows that kind of holding."""
    if h.price_source is None:
        return
    if not h.symbol:
        raise _422("enter the code to look prices up by (the scheme code, or the coin's id)")
    if h.kind not in SOURCE_KINDS[h.price_source]:
        raise _422(f"{h.price_source} prices are for {', '.join(SOURCE_KINDS[h.price_source])} holdings")


def _state(trades: list[HoldingTrade]) -> State:
    return replay([Trade(t.on, t.kind, Decimal(t.units), Decimal(t.amount)) for t in trades])


def _event_read(e: DepositEvent, today: date) -> EventRead:
    return EventRead(id=e.id, kind=e.kind, due_date=e.due_date, expected=e.expected, status=e.status, amount=e.amount, tds=e.tds,
                     transaction_id=e.transaction_id, last_error=e.last_error, overdue=e.status == "waiting" and e.due_date < today)


def _order(e: DepositEvent) -> tuple:
    return (e.due_date, e.kind != "instalment", e.kind == "maturity")


async def _events(ctx: RequestContext, holding: Holding) -> list[DepositEvent]:
    if not holding.is_deposit:
        return []
    return sorted((await ctx.db.execute(select(DepositEvent).where(DepositEvent.holding_id == holding.id))).scalars(), key=_order)


def _deposit_summary(h: Holding, trades: list[HoldingTrade], events: list[DepositEvent] | None, as_of: date) -> tuple[Decimal, DepositRead]:
    """What a deposit is worth now (its book balance plus the interest accrued since the last confirmed round) and its card."""
    state, book, principal = figures([t for t in trades if t.on <= as_of])
    closed = h.closed_on is not None and h.closed_on <= as_of
    # interest is confirmed as an `interest` trade when kept, a `dividend` trade when paid out
    # (never before the schedule began: terms added to a holding later accrue from that day)
    # (a round paid entirely as TDS has no trade, but its confirmed date still settles what accrued before it)
    settled = [e.due_date for e in (events or []) if e.kind == "interest" and e.status == "confirmed" and e.trade_id is None and e.due_date <= as_of]
    since = max([t.on for t in trades if t.on <= as_of and t.kind in ("interest", "dividend")] + [h.schedule_from] + settled)
    # the balance as it stood on `since` accrues from then; money paid in after it (RD instalments) from its own day
    _, book_then, principal_then = figures([t for t in trades if t.on <= since])
    base = book_then if h.interest_mode == "kept" else principal_then
    later = [t for t in trades if since < t.on <= as_of and t.kind == BUY]
    # nothing accrues past the maturity date, even before the maturity is confirmed
    until = min(as_of, h.maturity_date)
    rate = Decimal(h.rate)
    earned = accrued(base, rate, since, until) + sum((accrued(Decimal(t.amount), rate, t.on, until) for t in later), Decimal(0))
    value = Decimal(0) if closed or state.units <= 0 else money(book + earned)
    waiting = sorted((e for e in (events or []) if e.status == "waiting"), key=_order)
    card = DepositRead(
        deposit_ref=h.deposit_ref, start_date=h.start_date, maturity_date=h.maturity_date, schedule_from=h.schedule_from, rate=h.rate,
        compounding=h.compounding, interest_mode=h.interest_mode, instalment=h.instalment, pay_account_id=h.pay_account_id,
        book_balance=book, principal=principal, closed_on=h.closed_on, renewed_from_id=h.renewed_from_id,
        next_event=_event_read(waiting[0], as_of) if waiting else None,
        waiting_to_confirm=sum(1 for e in waiting if e.kind in ("interest", "maturity") and e.due_date <= as_of),
    )
    return value, card


def _summary(h: Holding, trades: list[HoldingTrade], prices: list[HoldingPrice], as_of: date, events: list[DepositEvent] | None = None) -> HoldingRead:
    state = _state([t for t in trades if t.on <= as_of])
    if h.is_deposit:
        value, card = _deposit_summary(h, trades, events, as_of)
        flows = list(state.flows)
        if state.units > 0:
            flows.append((as_of, value))
        return HoldingRead(
            id=h.id, name=h.name, kind=h.kind, project_id=h.project_id, account_id=h.account_id, currency=h.currency,
            symbol=h.symbol, notes=h.notes, units=state.units, cost=state.cost,
            price=None, price_date=None, estimated=True,
            depreciation_rate=h.depreciation_rate, nominee_name=h.nominee_name, price_source=h.price_source,
            market_value=value, unrealised=money(value - state.cost),
            realised=money(state.realised_gain), income=money(state.income), xirr=xirr(flows), deposit=card,
        )
    latest = next((p for p in prices if p.as_of <= as_of), None)
    price = Decimal(latest.price) if latest else None
    price_date = latest.as_of if latest else None
    estimated = False
    if h.depreciation_rate and state.units > 0:
        # from the last valuation, or from what it cost when there is none yet
        if latest is None:
            first_buy = next((t.on for t in trades if t.kind == "buy" and t.on <= as_of), None)
            if first_buy is not None:
                price, price_date = state.cost / state.units, first_buy
        if price is not None and price_date is not None and price_date < as_of:
            price = depreciated(price, price_date, as_of, Decimal(h.depreciation_rate))
            price_date, estimated = as_of, True
    value = market_value(state.units, price)
    flows = list(state.flows)
    if value is not None and state.units > 0:
        flows.append((as_of, value))
    rate = xirr(flows)
    return HoldingRead(
        id=h.id, name=h.name, kind=h.kind, project_id=h.project_id, account_id=h.account_id, currency=h.currency,
        symbol=h.symbol, notes=h.notes, units=state.units, cost=state.cost,
        price=price, price_date=price_date, estimated=estimated,
        depreciation_rate=h.depreciation_rate, nominee_name=h.nominee_name, price_source=h.price_source,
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
    if payload.deposit is not None and not ctx.sees_full_amounts(project.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="investments need access to the full amounts of the project")
    currency = await assert_known_currency(ctx.db, payload.currency)
    account = await _account(ctx, payload.name, PARENT[payload.kind], AccountType.asset, NormalBalance.debit, currency=currency)
    # a deposit's account holds exactly its book balance, so a deposit and another holding can't share one
    sharing = list((await ctx.db.execute(select(Holding).where(Holding.account_id == account.id))).scalars())
    if payload.deposit is not None and sharing:
        raise _422(f"a holding called {payload.name} already exists; give this deposit a different name")
    if any(other.is_deposit for other in sharing):
        raise _422(f"a deposit called {payload.name} already exists; give this holding a different name")
    if payload.deposit is not None and payload.deposit.pay_account_id is not None:
        await check_pay_account(ctx, payload.deposit.pay_account_id)
    h = Holding(household_id=ctx.household_id, project_id=project.id, account_id=account.id, name=payload.name, kind=payload.kind, currency=currency, symbol=payload.symbol, notes=payload.notes, created_by=ctx.user.id,
                depreciation_rate=payload.depreciation_rate, nominee_name=payload.nominee_name, price_source=payload.price_source)
    _check_source(h)
    ctx.db.add(h)
    await ctx.db.flush()
    if payload.deposit is not None:
        if payload.deposit.maturity_date <= _today() and payload.deposit.running:
            raise _422("a deposit that has already matured cannot be added as running")
        await open_deposit(ctx, h, payload.deposit, _today())
        return _summary(h, await _trades(ctx, h), [], _today(), await _events(ctx, h))
    return _summary(h, [], [], _today())


@router.get("/holdings", response_model=list[HoldingRead])
async def list_holdings(as_of: date | None = None, ctx: RequestContext = Depends(VIEW)) -> list[HoldingRead]:
    when = as_of or _today()
    out = []
    for h in (await ctx.db.execute(select(Holding).where(Holding.household_id == ctx.household_id).order_by(Holding.name))).scalars():
        if _visible(ctx, h):
            out.append(_summary(h, await _trades(ctx, h), await _prices(ctx, h), when, await _events(ctx, h)))
    return out


async def _detail(ctx: RequestContext, h: Holding) -> HoldingDetail:
    trades, prices = await _trades(ctx, h), await _prices(ctx, h)
    events = await _events(ctx, h)
    base = _summary(h, trades, prices, _today(), events)
    gains: dict[uuid.UUID, Decimal] = {}
    state = State()
    for t in sorted(trades, key=trade_order):
        r = apply(state, Trade(t.on, t.kind, Decimal(t.units), Decimal(t.amount)))
        if r is not None:
            gains[t.id] = r.gain
    return HoldingDetail(
        **base.model_dump(),
        trades=[TradeRead(id=t.id, on=t.on, kind=t.kind, units=t.units, amount=t.amount, note=t.note, transaction_id=t.transaction_id, gain=gains.get(t.id)) for t in reversed(trades)],
        prices=[PriceRead(id=p.id, as_of=p.as_of, price=p.price, source=p.source) for p in prices],
        documents=[DocumentRead(id=d.id, name=d.name, content_type=d.content_type, size=d.size, created_at=d.created_at) for d in await _documents(ctx, h)],
        events=[_event_read(e, _today()) for e in events],
    )


@router.get("/holdings/{holding_id}", response_model=HoldingDetail)
async def get_holding(holding_id: uuid.UUID, ctx: RequestContext = Depends(VIEW)) -> HoldingDetail:
    return await _detail(ctx, await _get(ctx, holding_id))


@router.post("/holdings/{holding_id}/trades", response_model=HoldingDetail, status_code=status.HTTP_201_CREATED)
async def add_trade(holding_id: uuid.UUID, payload: TradeIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    from app.api.v1.transactions import create_transaction

    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    if not ctx.sees_full_amounts(h.project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="investments need access to the full amounts of the project")
    if h.is_deposit:
        raise _422("use the deposit's schedule to record its money")
    trades = await _trades(ctx, h)
    if trades and payload.on < max(t.on for t in trades):
        raise _422("enter trades in date order: this one is dated before the last trade, which would change gains already posted")
    state = _state(trades)
    kind = payload.kind
    if kind in ("buy", "sell", "dividend") and payload.pay_account_id is None:
        raise _422("choose the account the money leaves or arrives in")
    if payload.pay_account_id is not None:
        await check_pay_account(ctx, payload.pay_account_id)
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


async def _deposit_for_write(ctx: RequestContext, holding_id: uuid.UUID, *, plain_ok: bool = False) -> Holding:
    """A deposit the caller may write to; with ``plain_ok``, also a deposit-kind holding that has no terms yet."""
    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    if not ctx.sees_full_amounts(h.project_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="investments need access to the full amounts of the project")
    if not h.is_deposit and not (plain_ok and h.kind in DEPOSIT_KINDS):
        raise _422("this holding has no deposit schedule")
    return h


@router.get("/deposits/upcoming", response_model=list[DepositUpcoming])
async def upcoming_deposit_events(days: int = Query(30, ge=0, le=366), ctx: RequestContext = Depends(VIEW)) -> list[DepositUpcoming]:
    """Waiting events of open deposits the caller can see: all that are overdue, and the ones due within ``days``."""
    today = _today()
    rows = (
        await ctx.db.execute(
            select(DepositEvent, Holding)
            .join(Holding, Holding.id == DepositEvent.holding_id)
            .where(
                Holding.household_id == ctx.household_id, Holding.closed_on.is_(None),
                DepositEvent.status == "waiting", DepositEvent.due_date <= today + timedelta(days=days),
            )
            .order_by(DepositEvent.due_date, Holding.name, DepositEvent.kind)
        )
    ).all()
    return [
        DepositUpcoming(holding_id=h.id, holding_name=h.name, event_id=e.id, kind=e.kind, due_date=e.due_date, expected=e.expected,
                        currency=h.currency, overdue=e.due_date < today, last_error=e.last_error)
        for e, h in rows if h.is_deposit and _visible(ctx, h)
    ]


@router.post("/holdings/deposits/run-due", response_model=RunDeposits)
async def run_due_instalments(ctx: RequestContext = Depends(require_permission("transaction.create"))) -> RunDeposits:
    """Post the recurring-deposit instalments that have fallen due (the timer does the same on its own)."""
    return RunDeposits(posted=await post_due_instalments(ctx, _today()))


@router.post("/holdings/{holding_id}/events/{event_id}/confirm", response_model=HoldingDetail)
async def confirm_deposit_event(holding_id: uuid.UUID, event_id: uuid.UUID, payload: ConfirmIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    """Post the interest or the maturity as the bank actually paid it."""
    h = await _deposit_for_write(ctx, holding_id)
    await confirm_event(ctx, h, event_id, payload, _today())
    return await _detail(ctx, h)


@router.post("/holdings/{holding_id}/events/{event_id}/skip", response_model=HoldingDetail)
async def skip_deposit_event(holding_id: uuid.UUID, event_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    h = await _deposit_for_write(ctx, holding_id)
    await skip_event(ctx, h, event_id, _today())
    return await _detail(ctx, h)


@router.post("/holdings/{holding_id}/close", response_model=HoldingDetail)
async def close_deposit_early(holding_id: uuid.UUID, payload: CloseIn, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    """Close a deposit before it matures, at what the bank paid."""
    h = await _deposit_for_write(ctx, holding_id)
    await close_deposit(ctx, h, payload, _today())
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


@router.patch("/holdings/{holding_id}", response_model=HoldingDetail)
async def update_holding(holding_id: uuid.UUID, payload: HoldingUpdate, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    """Change a holding's notes, code, automatic prices, depreciation or who should receive it."""
    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    changes = payload.model_dump(exclude_unset=True)
    changes.pop("deposit", None)
    if payload.deposit is not None:
        h = await _deposit_for_write(ctx, holding_id, plain_ok=True)
        if h.is_deposit:
            await edit_terms(ctx, h, payload.deposit, _today())
        else:  # details added later: the schedule starts today
            await add_terms(ctx, h, payload.deposit, _today())
    for field, value in changes.items():
        setattr(h, field, value)
    _check_source(h)
    await ctx.db.flush()
    return await _detail(ctx, h)


# --- documents kept with a holding --------------------------------------------------------------


@router.post("/holdings/{holding_id}/documents", response_model=HoldingDetail, status_code=status.HTTP_201_CREATED)
async def add_document(holding_id: uuid.UUID, file: UploadFile, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    h = await _get(ctx, holding_id)
    ctx.require_project_write(h.project_id)
    if len(await _documents(ctx, h)) >= MAX_DOCUMENTS:
        raise _422(f"a holding keeps up to {MAX_DOCUMENTS} documents; remove one first")
    key, ctype, size = await att.store_upload(ctx.household_id, file)
    ctx.db.add(HoldingDocument(household_id=ctx.household_id, holding_id=h.id, storage_key=key, name=att.sanitize_filename(file.filename),
                               content_type=ctype, size=size, created_by=ctx.user.id))
    await ctx.db.flush()
    return await _detail(ctx, h)


async def _document(ctx: RequestContext, holding_id: uuid.UUID, doc_id: uuid.UUID) -> tuple[Holding, HoldingDocument]:
    h = await _get(ctx, holding_id)
    d = (await ctx.db.execute(select(HoldingDocument).where(HoldingDocument.id == doc_id, HoldingDocument.holding_id == h.id))).scalar_one_or_none()
    if d is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="document not found")
    return h, d


@router.get("/holdings/{holding_id}/documents/{doc_id}")
async def get_document(holding_id: uuid.UUID, doc_id: uuid.UUID, ctx: RequestContext = Depends(VIEW)) -> FileResponse:
    _, d = await _document(ctx, holding_id, doc_id)
    return att.serve(d.storage_key, ctx.household_id, d.name, missing="document file missing")


@router.delete("/holdings/{holding_id}/documents/{doc_id}", response_model=HoldingDetail)
async def delete_document(holding_id: uuid.UUID, doc_id: uuid.UUID, ctx: RequestContext = Depends(require_permission("transaction.create"))) -> HoldingDetail:
    h, d = await _document(ctx, holding_id, doc_id)
    ctx.require_project_write(h.project_id)
    path = att.resolve(d.storage_key, ctx.household_id)
    await ctx.db.delete(d)
    await ctx.db.flush()
    if path is not None:
        path.unlink(missing_ok=True)
    return await _detail(ctx, h)


# --- the whole portfolio ------------------------------------------------------------------------


@router.get("/portfolio/history", response_model=PortfolioHistory)
async def portfolio_history(
    months: int = Query(default=24, ge=1, le=240),
    benchmark_rate: Decimal = Query(default=Decimal(7), ge=-50, le=100),
    ctx: RequestContext = Depends(VIEW),
) -> PortfolioHistory:
    """Month by month: what everything was worth, what it cost, and what the same money would be
    worth had it earned ``benchmark_rate`` percent a year instead."""
    today = _today()
    target = await household_currency(ctx.db, ctx.household_id)
    book = await load_rate_book(ctx.db, ctx.household_id)
    loaded = []
    for h in (await ctx.db.execute(select(Holding).where(Holding.household_id == ctx.household_id))).scalars():
        if _visible(ctx, h):
            loaded.append((h, await _trades(ctx, h), await _prices(ctx, h), await _events(ctx, h)))
    first = min((t.on for _, trades, _, _ in loaded for t in trades), default=None)
    if first is None:
        return PortfolioHistory(currency=target, benchmark_rate=benchmark_rate, points=[], missing_rates=[])
    y, m = today.year, today.month - (months - 1)
    while m <= 0:
        y, m = y - 1, m + 12
    start = max(first, date(y, m, 1))
    points: list[HistoryPoint] = []
    missing: set[str] = set()
    for when in month_ends(start, today):
        value = cost = Decimal(0)
        flows: list[tuple[date, Decimal]] = []
        priced = True
        for h, trades, prices, events in loaded:
            s = _summary(h, trades, prices, when, events)
            if s.units <= 0 and s.realised == 0 and s.income == 0:
                continue
            rate = Decimal(1) if h.currency == target else book.lookup(h.currency, target, when)
            if rate is None:
                missing.add(f"{h.currency} to {target}")
                continue
            if s.units > 0:
                if s.market_value is None:
                    priced = False
                    value += money(s.cost * rate)  # unpriced: counted at what it cost
                else:
                    value += money(s.market_value * rate)
                cost += money(s.cost * rate)
            flows += [(d, money(a * rate)) for d, a in _state([t for t in trades if t.on <= when]).flows]
        points.append(HistoryPoint(on=when, value=money(value), cost=money(cost), benchmark=benchmark_value(flows, when, benchmark_rate), all_priced=priced))
    return PortfolioHistory(currency=target, benchmark_rate=benchmark_rate, points=points, missing_rates=sorted(missing))


@router.get("/portfolio", response_model=Portfolio)
async def portfolio(as_of: date | None = None, ctx: RequestContext = Depends(VIEW)) -> Portfolio:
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
        if not _visible(ctx, h):
            continue
        trades, prices = await _trades(ctx, h), await _prices(ctx, h)
        s = _summary(h, trades, prices, when, await _events(ctx, h))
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
    ctx: RequestContext = Depends(VIEW),
) -> GainsReport:
    """Realised gains and losses on sales in the period, split into short and long term by how long the units were held."""
    end = date_to or _today()
    rows: list[GainRow] = []
    for h in (await ctx.db.execute(select(Holding).where(Holding.household_id == ctx.household_id).order_by(Holding.name))).scalars():
        if not _visible(ctx, h) or h.is_deposit:
            continue  # a deposit's return is interest; closing it is not a sale
        for r in _state(await _trades(ctx, h)).realised:
            if (date_from and r.sold < date_from) or r.sold > end:
                continue
            rows.append(GainRow(holding=h.name, kind=h.kind, sold=r.sold, units=r.units, proceeds=r.proceeds, cost=r.cost, gain=r.gain, days_held=r.days_held, term="long" if r.days_held >= long_term_days else "short", currency=h.currency))
    rows.sort(key=lambda r: (r.sold, r.holding))
    return GainsReport(
        date_from=date_from, date_to=end, long_term_days=long_term_days, rows=rows,
        short_total=sum((r.gain for r in rows if r.term == "short"), Decimal(0)), long_total=sum((r.gain for r in rows if r.term == "long"), Decimal(0)),
    )
