"""Opening a fixed or recurring deposit and keeping its waiting schedule: the database side of ``deposits``.

A deposit's ledger account holds its book balance (principal plus confirmed interest, minus what was
paid out). One unit of a deposit is one unit of currency, so its units and its cost both equal that balance.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import delete, select

from app.api.deps import RequestContext
from app.models.account import Account
from app.models.enums import AccountType, NormalBalance, ProjectAccessLevel, TransactionStatus
from app.models.holding import DepositEvent, Holding, HoldingTrade
from app.schemas.holding import ConfirmIn, DepositIn, DepositTermsUpdate
from app.schemas.transaction import TransactionCreate, TransactionLineInput
from app.services.account_visibility import assert_visible_accounts
from app.services.deposits import Planned, Terms, plan_events
from app.services.opening import ensure_opening_equity_account
from app.services.portfolio import BUY, DIVIDEND, INTEREST, SELL, State, Trade, apply, money, replay

# the dated events that count as interest or a maturity: what the schedule has got to
_PERIODIC = ("interest", "maturity")
TDS_ACCOUNT = "Tax deducted (claimable)"


def terms_of(h: Holding) -> Terms:
    return Terms(h.kind, h.start_date, h.maturity_date, Decimal(h.rate), h.compounding, h.interest_mode, Decimal(h.instalment) if h.instalment is not None else None)


def trade_order(t: HoldingTrade) -> tuple:
    """Date, then entry; a closing sale goes after the interest posted with it in the same request (same created_at)."""
    return (t.on, t.created_at, t.kind == SELL)


def figures(trades: list[HoldingTrade]) -> tuple[State, Decimal, Decimal]:
    """The replayed state, the book balance and the principal: what was put in, less the cost the closing sale took out."""
    state = replay([Trade(t.on, t.kind, Decimal(t.units), Decimal(t.amount)) for t in sorted(trades, key=trade_order)])
    put_in = sum((Decimal(t.amount) for t in trades if t.kind == BUY), Decimal(0))
    taken_out = sum((r.cost for r in state.realised), Decimal(0))
    return state, state.cost, put_in - taken_out


def _event(h: Holding, p: Planned) -> DepositEvent:
    return DepositEvent(household_id=h.household_id, holding_id=h.id, kind=p.kind, due_date=p.due, expected=p.expected, status="waiting")


async def open_deposit(ctx: RequestContext, h: Holding, d: DepositIn, today: date) -> None:
    """Post what the deposit starts with, keep its terms on the holding, and plan its events."""
    from app.api.v1.transactions import create_transaction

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
    ctx.db.add(HoldingTrade(household_id=ctx.household_id, holding_id=h.id, on=on, kind=BUY, units=d.amount, amount=d.amount, transaction_id=made.id))

    h.deposit_ref, h.start_date, h.maturity_date, h.rate = d.deposit_ref, d.start_date, d.maturity_date, d.rate
    h.compounding, h.interest_mode, h.instalment, h.pay_account_id = d.compounding, d.interest_mode, d.instalment, d.pay_account_id
    h.schedule_from = today if d.running else d.start_date
    await ctx.db.flush()
    for p in plan_events(terms_of(h), h.schedule_from, d.amount, d.amount):
        ctx.db.add(_event(h, p))
    await ctx.db.flush()


async def rebuild(ctx: RequestContext, h: Holding, today: date) -> None:
    """Replace the waiting events with a fresh plan from the book balance. Confirmed and skipped ones stay."""
    events = list((await ctx.db.execute(select(DepositEvent).where(DepositEvent.holding_id == h.id))).scalars())
    done = [e for e in events if e.status != "waiting"]
    trades = list((await ctx.db.execute(select(HoldingTrade).where(HoldingTrade.holding_id == h.id))).scalars())
    from_date = max((e.due_date for e in done if e.kind in _PERIODIC), default=h.schedule_from)
    # a waiting event dated on or before from_date (an instalment whose posting failed) stays for the owner to deal with
    await ctx.db.execute(delete(DepositEvent).where(DepositEvent.holding_id == h.id, DepositEvent.status == "waiting", DepositEvent.due_date > from_date))
    # the balance as it stood on from_date: instalments after it are projected by the plan, once
    # a round confirmed after its due date is dated later, but it is part of the balance the plan starts from
    linked = {e.trade_id for e in done if e.kind in _PERIODIC and e.trade_id is not None}
    _, book, principal = figures([t for t in trades if t.on <= from_date or t.id in linked])
    posted = {e.due_date for e in done if e.kind == "instalment"}  # confirmed: projected by the plan from here, but not listed again
    skipped = frozenset(e.due_date for e in done if e.kind == "instalment" and e.status == "skipped")  # never paid: no balance, no interest
    for p in plan_events(terms_of(h), from_date, book, principal, skipped):
        if p.kind == "instalment" and p.due in posted:
            continue
        ctx.db.add(_event(h, p))
    await ctx.db.flush()


# ---- confirming interest and the maturity, skipping, closing early, renewing ----


def _409(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _422(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _broken(what: object) -> RuntimeError:
    """A books invariant failed: raised (never an assert, which -O removes) so the request rolls back."""
    return RuntimeError(f"deposit books check failed: {what}")


def _not_after_today(on: date, today: date) -> None:
    # the server's day is UTC; east of it (India, the Gulf) the next day starts hours earlier
    if on > today + timedelta(days=1):
        raise _422(f"{on} is after today: confirm it once the bank has paid")


async def check_pay_account(ctx: RequestContext, account_id: uuid.UUID) -> None:
    """A deposit is paid from, and pays into, an asset or liability account of this household (a bank, or a credit card)."""
    acc = (await ctx.db.execute(select(Account).where(Account.id == account_id, Account.household_id == ctx.household_id))).scalar_one_or_none()
    if acc is None or acc.type not in (AccountType.asset, AccountType.liability):
        raise _422("choose an asset or liability account of this household to pay from")
    await assert_visible_accounts(ctx, [account_id])


async def _lock(ctx: RequestContext, h: Holding) -> Holding:
    """The holding, locked for this request and read fresh: a second click waits, then sees what the first did."""
    h = (await ctx.db.execute(select(Holding).where(Holding.id == h.id).with_for_update().execution_options(populate_existing=True))).scalar_one()
    if h.closed_on is not None:
        raise _409("this deposit is closed")
    return h


async def _locked_event(ctx: RequestContext, h: Holding, event_id: uuid.UUID) -> DepositEvent:
    ev = (await ctx.db.execute(
        select(DepositEvent).where(DepositEvent.id == event_id, DepositEvent.holding_id == h.id).with_for_update().execution_options(populate_existing=True)
    )).scalar_one_or_none()
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such event")
    if ev.status != "waiting":
        raise _409(f"this event is already {ev.status}")
    return ev


async def _trades(ctx: RequestContext, h: Holding) -> list[HoldingTrade]:
    return list((await ctx.db.execute(select(HoldingTrade).where(HoldingTrade.holding_id == h.id))).scalars())


async def _post(ctx: RequestContext, h: Holding, on: date, description: str, debits: list[tuple[uuid.UUID, Decimal]]) -> uuid.UUID:
    """One balanced entry from signed amounts: positive is a debit, negative a credit, zero is left out."""
    from app.api.v1.transactions import create_transaction

    if sum((a for _, a in debits), Decimal(0)) != 0:
        raise _broken(debits)
    lines = [TransactionLineInput(account_id=acc, direction="debit" if a > 0 else "credit", amount=abs(a)) for acc, a in debits if a != 0]
    made = await create_transaction(
        TransactionCreate(project_id=h.project_id, date=on, currency=h.currency, status=TransactionStatus.posted, description=description, lines=lines), ctx,
    )
    return made.id


async def _trade(ctx: RequestContext, h: Holding, on: date, kind: str, amount: Decimal, txn_id: uuid.UUID, units: Decimal | None = None) -> HoldingTrade:
    t = HoldingTrade(household_id=h.household_id, holding_id=h.id, on=on, kind=kind, units=amount if units is None else units, amount=amount, transaction_id=txn_id)
    ctx.db.add(t)
    await ctx.db.flush()
    return t


async def _interest_entry(ctx: RequestContext, h: Holding, on: date, net: Decimal, tds: Decimal, net_to: uuid.UUID) -> uuid.UUID:
    """Dr `net_to` the net, Dr claimable TDS, Cr interest income the gross (sides flip when a figure is negative)."""
    from app.api.v1.holdings import INCOME_ACCOUNT, _account

    income = await _account(ctx, INCOME_ACCOUNT, "4300", AccountType.income, NormalBalance.credit, currency=None)
    debits = [(net_to, net), (income.id, -(net + tds))]
    if tds:
        claimable = await _account(ctx, TDS_ACCOUNT, "1300", AccountType.asset, NormalBalance.debit, currency=None)
        debits.append((claimable.id, tds))
    return await _post(ctx, h, on, f"Interest: {h.name}", debits)


async def _skip_rest(ctx: RequestContext, h: Holding) -> None:
    for e in (await ctx.db.execute(select(DepositEvent).where(DepositEvent.holding_id == h.id, DepositEvent.status == "waiting"))).scalars():
        e.status = "skipped"
    await ctx.db.flush()


async def _renewal(ctx: RequestContext, h: Holding, body: ConfirmIn, on: date, pay: uuid.UUID | None) -> Holding:
    """The new deposit a renewal pays into, with its terms; its opening buy and schedule follow the closing entry."""
    from app.api.v1.holdings import PARENT, _account

    nt = body.new_terms
    if nt is None:
        raise _422("give the renewed deposit's rate, term and interest mode")
    if nt.maturity_date <= on:
        raise _422(f"the renewed deposit must mature after {on}")
    if nt.interest_mode != "kept" and pay is None:
        raise _422("choose the account the renewed deposit pays its interest to")
    name = (nt.deposit_ref or f"{h.name} (renewed)")[:200]
    account = await _account(ctx, name, PARENT["fixed_deposit"], AccountType.asset, NormalBalance.debit, currency=h.currency)
    if (await ctx.db.execute(select(Holding.id).where(Holding.account_id == account.id))).first() is not None:
        raise _422(f"a holding named {name} already exists; give the renewed deposit another reference")
    new = Holding(
        household_id=h.household_id, project_id=h.project_id, account_id=account.id, name=name, kind="fixed_deposit", currency=h.currency,
        created_by=ctx.user.id, renewed_from_id=h.id,
        deposit_ref=nt.deposit_ref or h.deposit_ref, start_date=on, maturity_date=nt.maturity_date, rate=nt.rate, compounding=nt.compounding,
        interest_mode=nt.interest_mode, instalment=None, pay_account_id=pay, schedule_from=on,
    )
    ctx.db.add(new)
    await ctx.db.flush()
    return new


async def _settle(ctx: RequestContext, h: Holding, on: date, body: ConfirmIn, verb: str) -> tuple[uuid.UUID, HoldingTrade]:
    """Book what the bank paid against the book balance, then move all of it out of the deposit, and close it."""
    M, T, R = body.amount, body.tds, body.renew
    trades = await _trades(ctx, h)
    last = max((t.on for t in trades), default=None)
    if last is not None and on < last:
        raise _422(f"the closing date can't be before the deposit's last entry on {last}")
    if M <= 0:
        raise _422("enter what the bank paid")
    # an instalment not yet in the books would otherwise be taken for interest
    unposted = (await ctx.db.execute(select(DepositEvent.due_date).where(
        DepositEvent.holding_id == h.id, DepositEvent.kind == "instalment", DepositEvent.status == "waiting", DepositEvent.due_date <= on,
    ).order_by(DepositEvent.due_date))).scalars().first()
    if unposted is not None:
        raise _409(f"post or skip the instalment of {unposted} first")
    pay = body.pay_account_id or h.pay_account_id
    if M - R > 0 and pay is None:
        raise _422("choose the account that receives the money")
    # checked and made before anything posts, so a refused renewal leaves the books alone
    new = await _renewal(ctx, h, body, on, pay) if R > 0 else None
    _, B, _ = figures(trades)
    # the difference between what was paid (plus TDS) and the book balance is interest: negative after a penalty.
    # TDS alone (M + T == B) still needs its entry: the deposit gives up T to the claimable account
    if M != B or T:
        txn = await _interest_entry(ctx, h, on, M - B, T, h.account_id)
        if M != B:
            await _trade(ctx, h, on, INTEREST, M - B, txn)
    state, book, _ = figures(await _trades(ctx, h))
    if book != M:
        raise _broken((book, M))
    debits: list[tuple[uuid.UUID, Decimal]] = [(h.account_id, -M)]
    if M - R > 0:
        if pay is None:
            raise _broken("no pay account")
        debits.append((pay, M - R))
    if new is not None:
        debits.append((new.account_id, R))
    txn = await _post(ctx, h, on, f"{verb}: {h.name}", debits)
    # every unit at its cost, so nothing is gained or lost: all the return went in as interest
    gained = apply(state, Trade(on, SELL, state.units, M))
    if gained is None or money(gained.gain) != 0:
        raise _broken(gained)
    sell = await _trade(ctx, h, on, SELL, M, txn, units=gained.units)
    h.closed_on = on
    if new is not None:
        await _trade(ctx, new, on, BUY, R, txn)
        for p in plan_events(terms_of(new), on, R, R):
            ctx.db.add(_event(new, p))
    await ctx.db.flush()
    return txn, sell


async def confirm_event(ctx: RequestContext, h: Holding, event_id: uuid.UUID, body: ConfirmIn, today: date) -> None:
    if body.pay_account_id is not None:
        await check_pay_account(ctx, body.pay_account_id)
    h = await _lock(ctx, h)
    ev = await _locked_event(ctx, h, event_id)
    if ev.kind == "instalment":
        raise _409("instalments post on their own on their due date")
    earlier = (await ctx.db.execute(select(DepositEvent.id).where(
        DepositEvent.holding_id == h.id, DepositEvent.status == "waiting", DepositEvent.kind.in_(_PERIODIC), DepositEvent.due_date < ev.due_date,
    ))).first()
    if earlier is not None:
        raise _409("an earlier interest date is still waiting: confirm the earlier one first")
    on = body.on or ev.due_date
    _not_after_today(on, today)
    if ev.kind == "interest":
        if body.renew > 0 or body.new_terms is not None:
            raise _422("a deposit is renewed at its maturity, not on an interest date")
        opened = min((t.on for t in await _trades(ctx, h)), default=None)
        if opened is not None and on < opened:
            raise _422(f"the interest date can't be before the deposit opened on {opened}")
        if body.amount + body.tds == 0:
            raise _422("enter the interest, or skip this date")
        kept = h.interest_mode == "kept"
        to = h.account_id if kept else (body.pay_account_id or h.pay_account_id)
        if to is None:
            raise _422("choose the account the interest was paid to")
        txn = await _interest_entry(ctx, h, on, body.amount, body.tds, to)
        trade = await _trade(ctx, h, on, INTEREST if kept else DIVIDEND, body.amount, txn) if body.amount > 0 else None
    else:
        txn, trade = await _settle(ctx, h, on, body, "Matured")
    ev.status, ev.amount, ev.tds, ev.transaction_id, ev.trade_id = "confirmed", body.amount, body.tds, txn, trade.id if trade else None
    await ctx.db.flush()
    if ev.kind == "interest":
        await rebuild(ctx, h, today)
    else:
        await _skip_rest(ctx, h)


async def skip_event(ctx: RequestContext, h: Holding, event_id: uuid.UUID, today: date) -> None:
    h = await _lock(ctx, h)
    ev = await _locked_event(ctx, h, event_id)
    if ev.kind == "maturity":
        raise _409("a maturity can't be skipped: confirm it, or close the deposit early")
    ev.status = "skipped"
    await ctx.db.flush()
    await rebuild(ctx, h, today)


async def close_deposit(ctx: RequestContext, h: Holding, body: ConfirmIn, today: date) -> None:
    if body.pay_account_id is not None:
        await check_pay_account(ctx, body.pay_account_id)
    if body.on is None:
        raise _422("enter the date the deposit was closed")
    _not_after_today(body.on, today)
    h = await _lock(ctx, h)
    await _settle(ctx, h, body.on, body, "Closed early")
    await _skip_rest(ctx, h)


# ---- instalments on the timer ----


async def _post_instalment(ctx: RequestContext, h: Holding, ev: DepositEvent) -> bool:
    """One instalment: Dr the deposit, Cr the pay account, dated on its due date, with its buy trade. On failure the reason is kept."""
    if h.pay_account_id is None:
        ev.last_error = "the deposit has no account to pay its instalments from"
        return False
    amount = Decimal(ev.expected)
    try:
        async with ctx.db.begin_nested():
            txn = await _post(ctx, h, ev.due_date, f"RD instalment: {h.name}", [(h.account_id, amount), (h.pay_account_id, -amount)])
            trade = await _trade(ctx, h, ev.due_date, BUY, amount, txn)
    except HTTPException as exc:
        ev.last_error = (exc.detail if isinstance(exc.detail, str) else str(exc.detail))[:500]
        return False
    ev.status, ev.amount, ev.transaction_id, ev.trade_id, ev.last_error = "confirmed", amount, txn, trade.id, None
    await ctx.db.flush()
    return True


async def post_due_instalments(ctx: RequestContext, today: date) -> int:
    """Post every waiting instalment due on or before ``today`` on an open deposit, oldest first; returns how many were made.

    A deposit whose instalment can't post is left alone from there on (the later ones wait behind it); the others carry on.
    """
    rows = (await ctx.db.execute(
        select(DepositEvent.id, DepositEvent.holding_id).where(
            DepositEvent.household_id == ctx.household_id, DepositEvent.kind == "instalment", DepositEvent.status == "waiting", DepositEvent.due_date <= today,
        ).order_by(DepositEvent.due_date, DepositEvent.holding_id, DepositEvent.id)
    )).all()
    made = 0
    stuck: set[uuid.UUID] = set()
    holdings: dict[uuid.UUID, Holding | None] = {}
    for event_id, holding_id in rows:
        if holding_id in stuck:
            continue
        if holding_id not in holdings:
            h = (await ctx.db.execute(select(Holding).where(Holding.id == holding_id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
            # a closed deposit, or one this user couldn't write to by hand, is left alone
            ok = h is not None and h.closed_on is None and ctx.can_access_project(h.project_id, ProjectAccessLevel.editor) and ctx.sees_full_amounts(h.project_id)
            holdings[holding_id] = h if ok else None
        h = holdings[holding_id]
        if h is None:
            continue
        # read fresh under the lock: a request that confirmed or skipped it a moment ago has the last word
        ev = (await ctx.db.execute(select(DepositEvent).where(DepositEvent.id == event_id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
        if ev is None or ev.status != "waiting":
            continue  # a rebuild replaced it since the scan
        if await _post_instalment(ctx, h, ev):
            made += 1
        else:
            stuck.add(holding_id)
    await ctx.db.flush()
    return made


# the terms the schedule's dates and figures come from
_PLANNING = ("rate", "maturity_date", "compounding", "interest_mode", "instalment")


async def edit_terms(ctx: RequestContext, h: Holding, terms: DepositTermsUpdate, today: date) -> None:
    """Change the terms the schedule is planned from, then plan the waiting events again. Confirmed and skipped ones stay."""
    h = await _lock(ctx, h)
    sent = terms.model_fields_set
    if "instalment" in sent and (h.kind != "recurring_deposit" or terms.instalment is None):
        raise _422("only a recurring deposit has an instalment, and it can't be cleared")
    if "start_date" in sent:
        raise _422("the start date of a deposit with a schedule can't change")
    if "balance_today" in sent:
        raise _422("the bank's balance is given only when the details are first added; after that, confirm each interest date")
    if "pay_account_id" in sent and terms.pay_account_id is not None:
        await check_pay_account(ctx, terms.pay_account_id)
    planned_from = [getattr(h, name) for name in _PLANNING]
    for name in ("deposit_ref", "rate", "maturity_date", "compounding", "interest_mode", "instalment", "pay_account_id"):
        if name in sent:
            setattr(h, name, getattr(terms, name))
    if h.pay_account_id is None and (h.kind == "recurring_deposit" or h.interest_mode != "kept"):
        raise _422("choose the account the deposit pays from or pays its interest to")
    if [getattr(h, name) for name in _PLANNING] == planned_from:
        # a new reference or account changes no figure: the waiting schedule stays as it is
        await ctx.db.flush()
        return
    # the plan runs on past everything already settled, instalments included
    done = (await ctx.db.execute(select(DepositEvent.due_date).where(DepositEvent.holding_id == h.id, DepositEvent.status != "waiting"))).scalars().all()
    after = max([h.schedule_from, *done])
    if h.maturity_date <= after:
        raise _422(f"the maturity date must be after {after}")
    await ctx.db.flush()
    await rebuild(ctx, h, today)


async def add_terms(ctx: RequestContext, h: Holding, terms: DepositTermsUpdate, today: date) -> None:
    """Give a plain deposit holding its terms: the schedule runs from today on what it already holds. Only interest the bank
    already added (``balance_today`` above the book balance) is posted, as interest earned today."""
    h = await _lock(ctx, h)
    if h.rate is not None:
        raise _409("this deposit already has its terms")
    # a deposit's account holds exactly its book balance, so it can't share one with another holding
    if (await ctx.db.execute(select(Holding.id).where(Holding.account_id == h.account_id, Holding.id != h.id))).first() is not None:
        raise _422(f"another holding called {h.name} uses the same account; add this deposit as a new holding with a different name")
    if terms.rate is None or terms.maturity_date is None:
        raise _422("give the deposit's interest rate and maturity date")
    rd = h.kind == "recurring_deposit"
    if rd and terms.instalment is None:
        raise _422("a recurring deposit needs its monthly instalment")
    if not rd and terms.instalment is not None:
        raise _422("a fixed deposit has no instalment")
    start = terms.start_date or today
    if start > today:
        raise _422("the start date can't be after today")
    if terms.maturity_date <= today:
        raise _422(f"the maturity date must be after {today}")
    mode = terms.interest_mode or "kept"
    if terms.pay_account_id is None and (rd or mode != "kept"):
        raise _422("choose the account the deposit pays from or pays its interest to")
    if terms.pay_account_id is not None:
        await check_pay_account(ctx, terms.pay_account_id)
    state, book, principal = figures(await _trades(ctx, h))
    if state.units <= 0 or book <= 0:
        raise _422("this holding holds nothing yet; add the deposit as a new holding instead")
    if terms.balance_today is not None and terms.balance_today < book:
        raise _422(f"the bank's balance is less than the {money(book)} recorded for this deposit; check its entries first")
    if terms.balance_today is not None and terms.balance_today > book:
        # interest the bank added before CountPanda knew the terms, booked as if confirmed today
        earned = terms.balance_today - book
        txn = await _interest_entry(ctx, h, today, earned, Decimal(0), h.account_id)
        await _trade(ctx, h, today, INTEREST, earned, txn)
        book += earned
    h.deposit_ref, h.start_date, h.maturity_date, h.rate = terms.deposit_ref, start, terms.maturity_date, terms.rate
    h.compounding, h.interest_mode, h.instalment, h.pay_account_id = terms.compounding or "quarterly", mode, terms.instalment, terms.pay_account_id
    h.schedule_from = today
    await ctx.db.flush()
    for p in plan_events(terms_of(h), today, book, principal):
        ctx.db.add(_event(h, p))
    await ctx.db.flush()
