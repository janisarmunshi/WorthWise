# Fixed and Recurring Deposits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Holdings of kind FD and RD carry their deposit terms and a schedule of events. RD instalments post on their own. Interest and maturity are posted at the bank's confirmed figure with TDS. A deposit can be paid out, renewed or closed early. Reminders reach the digest and the dashboard.

**Architecture:** Pure deposit arithmetic lives in `services/deposits.py`, which plans the events and their expected amounts. Posting lives in `services/deposit_posting.py`, which builds the ledger entries and the holding trades. There is a new `deposit_event` table and new nullable columns on `holding`. Deposit postings bypass `add_trade` (so its date-order check doesn't apply), but they reuse `create_transaction` and `HoldingTrade`. There is a new trade kind `interest`. On the frontend, `components/Deposits.tsx` holds the deposit pieces and `lib/deposits.ts` the helpers.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, Postgres RLS, pytest (integration `env` fixture); React 18 + TS, TanStack Query, vitest.

**Spec:** `docs/superpowers/specs/2026-12-20-fd-rd-deposits-design.md`, including its "Calls made after the builder check". Read both documents.

## Global Constraints

- Every posted interest figure is the one the owner confirmed. Nothing posts interest or maturity without a confirmation.
- Deposits never post to "Realised gains and losses". All of their return goes to "Dividends and interest" (under 4300).
- Claimable TDS goes to the account "Tax deducted (claimable)" under 1300, created on first use with `holdings._account`.
- After every posting, the deposit's ledger account equals its book balance: principal plus confirmed interest, minus what was paid out.
- Access is the same as holdings. Writing needs `transaction.create`, project write access and `sees_full_amounts`. Reading uses `_visible`. Digest items use `ctx.sees_item_in`.
- Money is rounded to cents with half-up rounding (`portfolio.money`). One unit of a deposit equals one unit of currency.
- Estimates are shown with "≈". The copy says "Confirm interest", never "accrue".
- Kind values are `fixed_deposit` and `recurring_deposit`. Interest modes are `kept`, `paid_monthly` and `paid_quarterly`. Compounding is `monthly`, `quarterly` (the default), `half_yearly` or `yearly`. Event kinds are `instalment`, `interest` and `maturity`. Statuses are `waiting`, `confirmed` and `skipped`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push or merge.
- Run backend tests from `backend/` with `uv run pytest`, and frontend tests from `frontend/` with `npx vitest run`. If vitest fails on a whole run with "Cannot read properties of undefined (reading 'config')", rerun it once.

## Review Focus

1. **Confirming interest after an RD instalment that is dated later** must succeed and post on the interest's own date. Test in Task 5: `test_interest_confirms_after_a_later_instalment`.
2. **Confirming the same event twice**, for example after a double click, must refuse the second confirmation with 409 and post nothing more. Test in Task 4: `test_an_event_confirms_once`.
3. **A deposit that is closed** takes no further confirmations, skips or instalments, and the timer ignores it. Test in Task 5: `test_closed_deposit_gets_no_more_instalments`.
4. **Editing the rate or dates after some confirmations** leaves the confirmed events, their entries and their amounts untouched. Test in Task 5: `test_editing_terms_rebuilds_only_waiting_events`.
5. **TDS larger than the gross interest, or a negative amount**, is refused with 422. A negative difference is allowed only as the interest at maturity or early closure. Test in Task 4: `test_confirm_validates_amounts`.

---

### Task 1: Deposit arithmetic

**Files:**
- Create: `backend/app/services/deposits.py`
- Test: `backend/tests/test_deposits.py`

**Interfaces:**
- Produces:
  - `Terms` (a frozen dataclass): `kind: str`, `start: date`, `maturity: date`, `rate: Decimal` (percent), `compounding: str`, `interest_mode: str`, `instalment: Decimal | None`.
  - `Planned` (a frozen dataclass): `kind: str`, `due: date`, `expected: Decimal`.
  - `plan_events(t: Terms, from_date: date, balance: Decimal, principal: Decimal) -> list[Planned]`. It returns the events dated strictly after `from_date`, in date order, with instalments before interest on the same day. `balance` is the book balance at `from_date`. `principal` is what has been put in (used by the paid-out modes).
    - For the maturity event, `expected` is the whole amount the bank pays: the projected balance plus the stub interest for kept interest, or the principal plus the stub interest for paid-out interest.
  - `accrued(balance: Decimal, rate: Decimal, since: date, on: date) -> Decimal`, which is `money(balance × rate/100 × days/365)`, or 0 when `on <= since`.
  - `PERIOD_MONTHS = {"monthly": 1, "quarterly": 3, "half_yearly": 6, "yearly": 12}`.

**Rules the tests pin:**
- **Event dates** use `recurrence.occurrence(start, "monthly", step, i)` for i ≥ 1. The step is:
  - kept interest: `PERIOD_MONTHS[compounding]`
  - `paid_monthly`: 1
  - `paid_quarterly`: 3
  - RD instalments: step 1
- Events stop before `maturity`. An interest date that falls on `maturity` becomes the maturity event and is not a separate event.
- **Interest for a period (p, d]:**
  - If d is exactly one step after p: `base × r/100 × step/12`.
  - Otherwise: `base × r/100 × days(p,d)/365`.
  - Plus, for each instalment dated k in (p, d]: `instalment × r/100 × days(k,d)/365`.
  - Each term is rounded separately.
  - `base` is the projected balance at p for kept interest, or the principal for paid-out interest.
  - For kept interest the projected balance grows by each instalment and each expected interest.
  - The first period of an already-running deposit is (from_date, first date], so it is a stub.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run** `uv run pytest tests/test_deposits.py -q`. Expected: it fails with an import error (`deposits` doesn't exist yet).
- [ ] **Step 3: Implement** `Terms`, `Planned`, `PERIOD_MONTHS`, `plan_events` and `accrued` in `services/deposits.py`, following the rules above. Reuse `portfolio.money` and `recurrence.occurrence`.
- [ ] **Step 4: Run** the same command. Expected: 5 passed.
- [ ] **Step 5: Commit** with the message `feat(deposits): schedule and interest arithmetic`.

---

### Task 2: Data model, migration, `interest` trade

**Files:**
- Create: `backend/migrations/versions/0029_deposits.py`
- Modify:
  - `backend/app/models/holding.py`: add the columns and the `DepositEvent` model
  - `backend/app/models/__init__.py`
  - `backend/app/db/rls.py`: add `"deposit_event"` to the household tables
  - `backend/app/services/portfolio.py`: the `interest` trade
  - `backend/app/schemas/holding.py`: `Kind` gets `"recurring_deposit"`; `TradeRead.kind` accepts `interest`
  - `backend/app/api/v1/holdings.py`: `PARENT["recurring_deposit"] = "1200"`
  - `frontend/src/lib/investments.ts`: add the kind with the label "Recurring deposit"
- Test: `backend/tests/test_portfolio.py`

**Interfaces:**
- **`holding` columns** (all nullable):
  - `deposit_ref String(200)`
  - `start_date Date`
  - `maturity_date Date`
  - `schedule_from Date`: the schedule covers events after this date
  - `rate Numeric(7,3)`
  - `compounding String(12)`
  - `interest_mode String(16)`
  - `instalment Numeric(20,4)`
  - `pay_account_id`: FK to account, `SET NULL`
  - `renewed_from_id`: FK to holding, `SET NULL`
  - `closed_on Date`
  - The property `Holding.is_deposit` is `kind in DEPOSIT_KINDS and rate is not None`.
- **`DepositEvent`** (table `deposit_event`):
  - `household_id`, `holding_id` (CASCADE), `kind String(12)`, `due_date Date`, `expected Numeric(20,4)`
  - `status String(10)`, default `'waiting'`
  - `amount Numeric(20,4)`, `tds Numeric(20,4)`
  - `transaction_id` (SET NULL), `trade_id` (FK to holding_trade, SET NULL)
  - `last_error String(500)`
  - Index on `(holding_id, due_date)`.
- **Migration:** follow the 0021 style: idempotent `_columns()` checks, `household_scoped_policy_sql`, `ww_app` grants, and `ww_system` SELECT on `deposit_event` (the timer has to find the households). Downgrade drops everything it added.
- **`portfolio.INTEREST = "interest"`**, added to `TRADE_TYPES`.
  - `apply` for a positive `interest` adds `Lot(on, amount, amount)`. It adds the amount to `income` and adds nothing to `flows`.
  - For a negative `interest`, it removes |amount| of units and the same cost from the oldest lots, with no `Realised`. It subtracts from `income`.

- [ ] **Step 1: Write the failing tests** in `tests/test_portfolio.py`:
  - `test_interest_adds_units_and_cost_without_a_cash_flow`: buy 1000 units for 1000, then interest 18. Expect units 1018, cost 1018, income 18, flows `[(d, -1000)]`.
  - `test_negative_interest_takes_cost_off_without_a_gain`: then interest −10. Expect units 1008, cost 1008, `realised == []`.
  - `test_selling_a_deposit_at_its_cost_realises_nothing`: sell 1008 for 1008. Expect a realised gain of 0.
- [ ] **Step 2: Run** `uv run pytest tests/test_portfolio.py -q`. Expected: the 3 new tests fail.
- [ ] **Step 3: Implement** the model, the migration, the RLS entry, the `portfolio` change and the kind lists.
- [ ] **Step 4: Run** `uv run pytest tests/test_portfolio.py tests/integration/test_holdings.py -q`. Expected: all pass, because the existing holding tests still pass with the migration applied.
- [ ] **Step 5: Commit** with the message `feat(deposits): deposit columns, deposit_event table, interest trade`.

---

### Task 3: Creating deposits and showing them

**Files:**
- Create: `backend/app/services/deposit_posting.py`
- Modify: `backend/app/schemas/holding.py`, `backend/app/api/v1/holdings.py` (`create_holding`, `_summary`, `_detail`)
- Test: `backend/tests/integration/test_deposits.py`

**Interfaces:**
- Consumes: `plan_events`, `accrued` and `Terms` from Task 1; `DepositEvent` and `Holding.is_deposit` from Task 2.
- **`DepositIn`** (pydantic, optional on `HoldingIn` as `deposit: DepositIn | None`):
  - `deposit_ref`, `start_date`, `maturity_date` (must be after the start), `rate` (>0, ≤50), `compounding`, `interest_mode`
  - `amount: Decimal > 0`: the FD principal, or the RD's first instalment
  - `instalment: Decimal | None`: required for an RD, refused for an FD
  - `pay_account_id`: required unless `running` is set
  - `running: bool = False`. When true, `amount` is today's balance and `principal: Decimal | None` is what was put in (it defaults to `amount`).
  - A kind that isn't a deposit, sent with `deposit`, gets 422.
- **`EventRead`:** `id`, `kind`, `due_date`, `expected`, `status`, `amount`, `tds`, `transaction_id`, `last_error`, `overdue: bool`.
- **`DepositRead`:** the terms, plus `book_balance`, `principal`, `closed_on`, `renewed_from_id`, `next_event: EventRead | None` (the earliest waiting event) and `waiting_to_confirm: int` (waiting interest or maturity events whose due date is today or earlier).
- `HoldingRead.deposit: DepositRead | None = None` and `HoldingDetail.events: list[EventRead] = []`.
- **`deposit_posting.open_deposit(ctx, h: Holding, d: DepositIn, today: date) -> None`:**
  - Posts the opening `buy`:
    - normally: Dr deposit, Cr pay account, dated `start_date`
    - for a running deposit: Dr deposit, Cr the opening equity account from `opening.ensure_opening_equity_account`, dated `today`
  - Saves the terms. `schedule_from` is `start_date`, or `today` when running.
  - Inserts the events from `plan_events`.
- **`deposit_posting.rebuild(ctx, h: Holding, today: date) -> None`:**
  - Deletes the waiting events.
  - The new `from_date` is the latest confirmed or skipped interest/maturity date, else `schedule_from`. Waiting instalments are only rebuilt after the last posted one.
  - Re-plans from the current book balance and principal.
  - It is used by Tasks 4 and 5.
- **Value:** for a deposit holding, `_summary` sets `price = None`, `estimated = True` and `market_value = book + accrued(base, rate, since, today)`.
  - `since` is the latest confirmed interest event date, else `schedule_from`.
  - `base` is the book balance for kept interest, else the principal.
  - `unrealised` is the accrued part, and XIRR takes `market_value` as its end value.
  - A closed deposit has a value of 0.
- **Principal** is the sum of `buy` amounts minus the cost taken out by the closing `sell`.

- [ ] **Step 1: Write the failing integration tests.** Use the setup style of `test_holdings.py`, with a monkeypatched `holdings_api._today`, and a `_deposit(client, own, b, **over)` helper that posts an FD of 100000 at 7.2% from 2026-01-01 to 2027-01-01, kept interest, paid from `b["cash"]`.
  - `test_an_fd_posts_its_principal_and_plans_its_events`:
    - The account balance is 100000, and cash went down by 100000.
    - `detail["events"]` gives the four (kind, due, expected) rows from Task 1.
    - `deposit.next_event.due_date == "2026-04-01"`.
  - `test_value_now_is_book_plus_accrued_and_marked_estimate`: today is 2026-02-01. Expect `market_value == 100611.51` (100000 × 7.2% × 31/365 = 611.51), `estimated` true and `cost == 100000`.
  - `test_a_running_rd_starts_from_today_against_opening_equity`:
    - Today is 2026-05-01. Send `running=True`, `amount=4000`, `instalment=1000`, start 2026-01-01.
    - The first event is an instalment on 2026-06-01.
    - The opening entry credits the opening equity account.
  - `test_deposit_fields_are_checked`:
    - An RD without an instalment gives 422.
    - An FD with an instalment gives 422.
    - A maturity before the start gives 422.
    - `deposit` sent on a stock gives 422.
  - `test_a_viewer_without_full_amounts_does_not_see_deposits`: copy the member_sql pattern from `test_loans.py:88`. The list is empty and the detail returns 404.
- [ ] **Step 2: Run** `uv run pytest tests/integration/test_deposits.py -q`. Expected: all fail.
- [ ] **Step 3: Implement** the schemas, `open_deposit`, `rebuild`, the change to `create_holding` (it calls `open_deposit` when `deposit` is set), and the deposit value in `_summary`/`_detail`. `add_trade` on a holding where `is_deposit` is true returns 422 "use the deposit's schedule to record its money". That is a plan ruling: the schedule stays the only writer.
- [ ] **Step 4: Run** the test file and `tests/integration/test_holdings.py`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `feat(deposits): open FDs and RDs with their schedule and estimated value`.

---

### Task 4: Confirming interest and maturity, closing, renewing

**Files:**
- Modify: `backend/app/services/deposit_posting.py`, `backend/app/api/v1/holdings.py`, `backend/app/schemas/holding.py`
- Test: `backend/tests/integration/test_deposits.py`

**Interfaces:**
- **`ConfirmIn`:**
  - `on: date` (defaults to the event's due date)
  - `amount: Decimal`: what reached the deposit or the bank, after TDS; ≥ 0
  - `tds: Decimal = 0`: ≥ 0
  - For a maturity: `pay_account_id`, `renew: Decimal = 0` (0 ≤ renew ≤ amount), and `new_terms: DepositIn | None` (required when `renew > 0`; its `amount`, `start_date` and pay account are ignored).
- **`CloseIn`:** `on`, `amount`, `tds`, `pay_account_id`, `renew`, `new_terms`.
- **Endpoints**, all returning `HoldingDetail` and requiring write access plus full amounts:
  - `POST /holdings/{id}/events/{event_id}/confirm`:
    - 404 for an unknown event.
    - 409 "already confirmed" when the event isn't waiting.
    - 409 for an instalment event (those post automatically).
    - 409 when an earlier interest or maturity event is still waiting ("confirm the earlier one first").
  - `POST /holdings/{id}/events/{event_id}/skip`: only for waiting events; skipping a maturity gets 409.
  - `POST /holdings/{id}/close`: early closure on `on`.
  - All three return 409 "this deposit is closed" when `closed_on` is set.
- **Interest postings** (G = amount + tds):
  - kept: Dr deposit `amount`, Dr TDS `tds`, Cr income G, plus an `interest` trade of `amount`
  - paid out: Dr pay account `amount`, Dr TDS `tds`, Cr income G, plus a `dividend` trade of `amount`
  - Each is posted dated `on`, with the description "Interest: {name}".
- **Maturity and closing**, with book balance B, paid amount M = amount and T = tds:
  - First, if `M + T − B != 0`: the interest entry for the difference (Dr deposit M−B and Dr TDS T against Cr income M+T−B, flipping the sides as needed when it's negative), plus an `interest` trade of M−B.
  - Then the closing entry: Dr pay account M−R and Dr new deposit R against Cr deposit M. This is a `sell` trade of all units for M, with gain 0, and the description "Matured: {name}" or "Closed early: {name}".
  - Then `closed_on = on`, and every remaining waiting event becomes skipped.
  - **For R > 0:** a new holding is created in the same project and currency, named `{name} (renewed)` unless `new_terms.deposit_ref` says otherwise. `renewed_from_id` points at the old one. Its opening `buy` of R is linked to the closing transaction (no second entry), `start_date = on`, and the schedule is built in the same request.
- After each interest confirmation, `rebuild` runs so the next expected figures start from the new balance.

- [ ] **Step 1: Write the failing tests:**
  - `test_confirming_kept_interest_posts_net_tds_and_gross_income`:
    - Confirm Q1 with amount 1620 and tds 180.
    - Expect income Cr 1800.00, deposit Dr 1620, and a debit of 180 to the account named "Tax deducted (claimable)" whose parent code is 1300.
    - The deposit balance is 101620, and the next expected figure is 1829.16.
  - `test_paid_out_interest_goes_to_the_bank`:
    - A `paid_quarterly` FD; confirm with amount 1800.
    - Cash Dr 1800 and a `dividend` trade. The deposit balance is unchanged.
  - `test_an_event_confirms_once`: the second confirm returns 409, and the transaction count is unchanged.
  - `test_confirm_validates_amounts`: amount −1 gives 422; tds −1 gives 422; a confirm out of order gives 409; confirming an instalment gives 409.
  - `test_maturity_books_the_difference_as_interest_and_pays_out`:
    - FD kept: confirm the three quarters at their expected figures, then the maturity with amount 107000 and tds 300.
    - Expect an interest entry of 107300 − 105497.78 = 1802.22 gross.
    - The closing entry: cash Dr 107000, deposit Cr 107000.
    - The deposit account balance is 0, `realised == 0`, `closed_on` is set and no events are waiting.
    - "Realised gains and losses" has no lines.
  - `test_early_close_with_a_penalty_books_negative_interest`:
    - Close on 2026-03-01 with amount 99500. The difference is −500: income Dr 500, deposit Cr 500.
    - The closing entry is for 99500, and the waiting events become skipped.
  - `test_partial_renewal_makes_a_new_deposit_from_the_same_entry`:
    - A maturity paying 107396.74 with renew 100000 and new terms at 7.5% for 1 year.
    - One closing transaction: cash Dr 7396.74 and new deposit Dr 100000.
    - The new holding has `renewed_from_id`, a book balance of 100000, a start on the confirmation date and planned events.
    - Its opening `buy` has the same `transaction_id` as the closing entry.
  - `test_closed_deposit_refuses_confirm_skip_and_close`: each returns 409.
- [ ] **Step 2: Run** `uv run pytest tests/integration/test_deposits.py -q`. Expected: the new tests fail.
- [ ] **Step 3: Implement** `confirm_event(ctx, h, ev, body, today)`, `skip_event(ctx, h, ev)` and `close_deposit(ctx, h, body, today)` in `deposit_posting.py`, and the three routes in `holdings.py`. Lock the event row with `SELECT … FOR UPDATE` so a double click can't post twice.
- [ ] **Step 4: Run** the test file. Expected: all pass.
- [ ] **Step 5: Commit** with the message `feat(deposits): confirm interest and maturity, close early, renew`.

---

### Task 5: RD instalments on the timer, editing terms

**Files:**
- Modify:
  - `backend/app/services/deposit_posting.py`
  - `backend/app/services/recurring_worker.py`: household selection plus a call
  - `backend/app/api/v1/holdings.py`: a `run-due` route for tests, mirroring `/loans/run-due`; `update_holding` accepts `deposit` term changes
  - `backend/app/schemas/holding.py`: `HoldingUpdate.deposit: DepositTermsUpdate | None` with `rate`, `maturity_date`, `compounding`, `interest_mode`, `instalment` and `deposit_ref`, all optional
- Test: `backend/tests/integration/test_deposits.py`

**Interfaces:**
- **`deposit_posting.post_due_instalments(ctx, today: date) -> int`:**
  - Covers waiting `instalment` events with `due_date <= today` on open deposits, oldest first, posted through `ctx.db.begin_nested()` the way `loans.post_installment` works.
  - Each posts Dr deposit, Cr `pay_account_id`, with a `buy` trade and the description "RD instalment: {name}".
  - On an `HTTPException` it stores `last_error`, stops that holding and moves on to the next one.
  - Interest events never block instalments.
- **`POST /holdings/deposits/run-due`** returns `{"posted": n}` and needs `transaction.create`.
- **The worker** adds the households that have waiting instalment events due by today on open deposits, picking the user as `created_by or owner` the way the loans query does. It calls `post_due_instalments` after `post_due_installments`.
- **PATCH with `deposit`** saves the changed terms, then calls `rebuild`. A PATCH on a closed deposit gets 409.

- [ ] **Step 1: Write the failing tests:**
  - `test_rd_instalments_post_when_due_and_only_once`:
    - An RD from 2026-01-01; today is 2026-03-05. `run-due` posts 2 instalments (02-01 and 03-01).
    - Running it again posts 0. The balance is 3000, and cash went down by 3000.
  - `test_a_failing_instalment_stops_only_that_deposit`: point `pay_account_id` at an account the household can't post to (archive it). Expect `last_error` to be set, later instalments to stay waiting and the other RD to still post.
  - `test_interest_confirms_after_a_later_instalment`: an RD from 2026-01-01 with today 2026-04-10. `run-due` posts the instalments through 04-01. Confirming the 2026-04-01 interest then returns 201, with a transaction dated 2026-04-01.
  - `test_closed_deposit_gets_no_more_instalments`: close it early, move today forward, and `run-due` posts 0.
  - `test_editing_terms_rebuilds_only_waiting_events`:
    - Confirm Q1, then PATCH the rate to 8.
    - The Q1 event, its amount and its transaction are unchanged.
    - The next expected figure is 101800 × 8% × 3/12 = 2036.00.
  - `test_worker_posts_rd_instalments`: call `recurring_worker.run_once(date(2026,3,5))` and expect the instalments to be posted, the same way the existing worker tests do it (see `tests/integration/test_recurring.py`).
- [ ] **Step 2: Run** the tests. Expected: they fail.
- [ ] **Step 3: Implement** the changes listed above.
- [ ] **Step 4: Run** `uv run pytest tests/integration/test_deposits.py tests/integration/test_recurring.py tests/integration/test_loans.py -q`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `feat(deposits): RD instalments post on the timer; editing terms rebuilds the schedule`.

---

### Task 6: Upcoming endpoint and the digest

**Files:**
- Modify: `backend/app/api/v1/holdings.py`, `backend/app/schemas/holding.py`, `backend/app/services/reminders.py`
- Test: `backend/tests/integration/test_deposits.py`, `backend/tests/integration/test_reminders.py`

**Interfaces:**
- **`GET /deposits/upcoming?days=30`** returns `list[DepositUpcoming]`:
  - `holding_id`, `holding_name`, `event_id`, `kind`, `due_date`, `expected`, `currency`, `overdue`
  - It lists waiting events on open, visible deposits with `due_date <= today + days`, including all overdue ones, sorted by date.
  - It needs `VIEW`.
- **Digest:** `reminders.HOLDING = "holding"`. `_due_items` adds waiting deposit events on open deposits with `due_date <= end`. Each is included if `due_date >= start`, or if it's overdue (interest or maturity, every day).
  - Titles:
    - `"{name}: interest to confirm"`
    - `"{name}: matures"`
    - `"{name}: RD instalment"`
    - overdue ones add `", waiting since {fmt_short_date(due, start)}"`
  - Amount: `expected`.
  - The member filter becomes `i.kind not in (LENDING, HOLDING) or ctx.sees_item_in(i.project_id)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_upcoming_lists_waiting_events_and_overdue_first`: today is 2026-04-10, with an FD whose Q1 hasn't been confirmed. The list starts with the 2026-04-01 interest with `overdue` true. A viewer without full amounts gets `[]`.
  - `test_digest_lists_deposit_maturity_and_overdue_interest_every_day`: in `test_reminders.py`, copy the setup style of `test_digest_lists_money_lent_due_soon`. An FD maturing tomorrow appears as "matures". An interest that is 3 days overdue appears with "waiting since", both on the next morning and on the one after.
  - `test_deposit_lines_only_for_members_who_could_open_them`: copy `test_money_lent_only_for_members_who_could_open_it` with a deposit in place of money lent.
- [ ] **Step 2: Run** the tests. Expected: they fail.
- [ ] **Step 3: Implement** the endpoint and the digest items.
- [ ] **Step 4: Run** `uv run pytest tests/integration/test_deposits.py tests/integration/test_reminders.py -q`. Expected: all pass.
- [ ] **Step 5: Commit** with the message `feat(deposits): upcoming list and digest reminders`.

---

### Task 7: Frontend

**Files:**
- Create: `frontend/src/components/Deposits.tsx`, `frontend/src/lib/deposits.ts`, `frontend/src/lib/__tests__/deposits.test.ts`
- Modify:
  - `frontend/src/lib/api.ts`: types `DepositIn`, `DepositRead`, `DepositEvent`, `DepositUpcoming`; methods `confirmDepositEvent`, `skipDepositEvent`, `closeDeposit`, `depositUpcoming`; `createHolding` and `updateHolding` accept `deposit`
  - `frontend/src/components/Investments.tsx`: the add form shows `DepositFields` for the two kinds; `HoldingPanel` shows `DepositPanel` when `d.deposit` is set
  - `frontend/src/components/Dashboard.tsx`: merges `depositUpcoming` into "Coming up"
  - `frontend/src/lib/dashboard.ts`: nothing new beyond the import

**Interfaces:**
- **`lib/deposits.ts`:**
  - `isDepositKind(kind: HoldingKind): boolean`
  - `eventTitle(e: { kind: string }): string` returns "RD instalment", "Interest to confirm" or "Maturity"
  - `depositUpcoming(items: DepositUpcoming[]): Upcoming[]` sets `id = event_id`, `name = "{holding_name}: {eventTitle}"`, `amount = expected`, mode `'post'` for an instalment and `'draft'` otherwise, and `overdue` from the item.
  - `validateDeposit(kind, form): string | null` returns the first error in plain words: "Choose the maturity date after the start date", "Enter the monthly instalment", "Choose the account the money comes from".
- **`Deposits.tsx`** exports `DepositFields`, `DepositPanel`, `ConfirmEventDialog` and `CloseEarlyDialog`.
  - **`DepositPanel`** shows:
    - the ref
    - "{rate}% · matures {date}"
    - "Put in" (principal) and "Book" (book balance)
    - "Value now ≈ {market_value}"
    - the next event with a `[Confirm]` button when it's a waiting interest or maturity that is due today or earlier, and otherwise "≈ {expected}"
    - the schedule list, with Skip on waiting events except the maturity
    - a "Close early" button
  - **`ConfirmEventDialog`:**
    - date and amount are pre-filled; a TDS box
    - for a maturity: "Pay into" (an account select) and "Renew" (an amount, which reveals rate, maturity date and interest mode)
  - Touch targets are at least 44px. Use theme tokens, and the `text-gain` class for interest.

- [ ] **Step 1: Write the failing tests** in `deposits.test.ts`:
  - `depositUpcoming` maps the fields above and sets the modes.
  - `eventTitle` covers each kind.
  - `validateDeposit` returns each of the three messages, and null when the form is valid.
- [ ] **Step 2: Run** `npx vitest run src/lib/__tests__/deposits.test.ts`. Expected: it fails.
- [ ] **Step 3: Implement** `lib/deposits.ts`, the api types, `Deposits.tsx` and the hookups in Investments and Dashboard.
- [ ] **Step 4: Run** `npx vitest run src/lib/__tests__/deposits.test.ts && npx tsc --noEmit`. Expected: the tests pass and there are no type errors.
- [ ] **Step 5: Commit** with the message `feat(deposits): deposit fields, card, confirm and close dialogs, dashboard items`.

---

### Task 8: Whole-branch verification

- [ ] **Step 1:** Run the whole backend suite with `uv run pytest -q` from `backend/`. Expected: all pass. Report the count.
- [ ] **Step 2:** Run `npx vitest run`, then `npx tsc --noEmit`, then `npm run build` from `frontend/`. Expected: all green, and the main bundle doesn't grow by more than 5 KB (Deposits can be lazy like the other pages if it does).
- [ ] **Step 3:** Take screenshots with the dev server on 5191 and the `repshot.py` mock, extended with a deposit holding, its events and the upcoming list:
  - the Investments add form with FD selected
  - the deposit card
  - the confirm dialog for a maturity with Renew opened
  - the dashboard "Coming up"
  - each in light and dark, at 1280 and at 390 width
  - Expected: no overlap or clipping, "≈" on every estimate.
- [ ] **Step 4:** Commit any fixes. The final reviewer then reviews the whole branch (it touches money, so it gets the careful review).
