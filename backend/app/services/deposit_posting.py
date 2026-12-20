"""Opening a fixed or recurring deposit and keeping its waiting schedule: the database side of ``deposits``.

A deposit's ledger account holds its book balance (principal plus confirmed interest, minus what was
paid out). One unit of a deposit is one unit of currency, so its units and its cost both equal that balance.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select

from app.api.deps import RequestContext
from app.models.enums import TransactionStatus
from app.models.holding import DepositEvent, Holding, HoldingTrade
from app.schemas.holding import DepositIn
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.deposits import Planned, Terms, plan_events
from app.services.opening import ensure_opening_equity_account
from app.services.portfolio import BUY, INTEREST, State, Trade, apply, replay

# the dated events that count as interest or a maturity: what the schedule has got to
_PERIODIC = ("interest", "maturity")


def terms_of(h: Holding) -> Terms:
    return Terms(h.kind, h.start_date, h.maturity_date, Decimal(h.rate), h.compounding, h.interest_mode, Decimal(h.instalment) if h.instalment is not None else None)


def figures(trades: list[HoldingTrade]) -> tuple[State, Decimal, Decimal]:
    """The replayed state, the book balance and the principal: what was put in, less the cost the closing sale took out."""
    state = replay([Trade(t.on, t.kind, Decimal(t.units), Decimal(t.amount)) for t in sorted(trades, key=lambda x: (x.on, x.created_at))])
    put_in = sum((Decimal(t.amount) for t in trades if t.kind == BUY), Decimal(0))
    taken_out = sum((r.cost for r in state.realised), Decimal(0))
    return state, state.cost, put_in - taken_out


def _event(h: Holding, p: Planned) -> DepositEvent:
    return DepositEvent(household_id=h.household_id, holding_id=h.id, kind=p.kind, due_date=p.due, expected=p.expected, status="waiting")


async def open_deposit(ctx: RequestContext, h: Holding, d: DepositIn, today: date) -> None:
    """Post what the deposit starts with, keep its terms on the holding, and plan its events."""
    from app.api.v1.transactions import create_transaction

    principal = d.principal if d.running and d.principal is not None else d.amount
    D, C = "debit", "credit"
    if d.running:
        # already under way: today's balance comes in against opening balance equity
        source = (await ensure_opening_equity_account(ctx.db, household_id=ctx.household_id)).id
        on, description = today, f"Deposit brought in at its balance: {h.name}"
    else:
        source, on, description = d.pay_account_id, d.start_date, f"Deposit placed: {h.name}"
    made = await create_transaction(
        TransactionCreate(
            project_id=h.project_id, date=on, currency=h.currency, status=TransactionStatus.posted, description=description,
            lines=[TransactionLineInput(account_id=h.account_id, direction=D, amount=d.amount), TransactionLineInput(account_id=source, direction=C, amount=d.amount)],
        ),
        ctx,
    )
    ctx.db.add(HoldingTrade(household_id=ctx.household_id, holding_id=h.id, on=on, kind=BUY, units=principal, amount=principal, transaction_id=made.id))
    if d.amount > principal:  # the interest already added to a running deposit
        extra = d.amount - principal
        ctx.db.add(HoldingTrade(household_id=ctx.household_id, holding_id=h.id, on=on, kind=INTEREST, units=extra, amount=extra, note="interest earned before it was added here", transaction_id=made.id))

    h.deposit_ref, h.start_date, h.maturity_date, h.rate = d.deposit_ref, d.start_date, d.maturity_date, d.rate
    h.compounding, h.interest_mode, h.instalment, h.pay_account_id = d.compounding, d.interest_mode, d.instalment, d.pay_account_id
    h.schedule_from = today if d.running else d.start_date
    await ctx.db.flush()
    for p in plan_events(terms_of(h), h.schedule_from, d.amount, principal):
        ctx.db.add(_event(h, p))
    await ctx.db.flush()


async def rebuild(ctx: RequestContext, h: Holding, today: date) -> None:
    """Replace the waiting events with a fresh plan from the book balance. Confirmed and skipped ones stay."""
    events = list((await ctx.db.execute(select(DepositEvent).where(DepositEvent.holding_id == h.id))).scalars())
    done = [e for e in events if e.status != "waiting"]
    await ctx.db.execute(delete(DepositEvent).where(DepositEvent.holding_id == h.id, DepositEvent.status == "waiting"))
    trades = list((await ctx.db.execute(select(HoldingTrade).where(HoldingTrade.holding_id == h.id))).scalars())
    from_date = max((e.due_date for e in done if e.kind in _PERIODIC), default=h.schedule_from)
    # the balance as it stood on from_date: instalments after it are projected by the plan, once
    _, book, principal = figures([t for t in trades if t.on <= from_date])
    posted = {e.due_date for e in done if e.kind == "instalment"}  # confirmed or skipped: only their interest effect is kept
    for p in plan_events(terms_of(h), from_date, book, principal):
        if p.kind == "instalment" and p.due in posted:
            continue
        ctx.db.add(_event(h, p))
    await ctx.db.flush()
