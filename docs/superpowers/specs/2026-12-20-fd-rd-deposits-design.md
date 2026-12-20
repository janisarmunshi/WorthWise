# Fixed and recurring deposits — design

Date: 2026-12-20. Status: draft for the owner's approval.

## Why

The owner wants to keep their fixed deposits (FDs) and recurring deposits (RDs) in WorthWise properly.
Today an FD can only be a plain holding of kind `fixed_deposit`. It has no rate or maturity date and no
reminder. Interest that stays inside the deposit has no entry, because "Dividend or interest" always
pays into a bank account. RD instalments made by a recurring entry never reach the Investments page,
because that page counts only trades.

Success means that each deposit shows what was put in and an estimate of what it is worth today. The
owner is reminded before it matures. Interest and maturity are booked at the bank's real figure with
one confirmation, and RD instalments record themselves.

## Decisions made by the owner

- **Interest is a mix.** The app calculates the expected interest and shows the value growing. When
  interest is due, or at maturity, the app pre-fills its figure and the owner confirms or corrects it
  against the bank's figure. Nothing about interest is posted without that confirmation.
- **Both interest styles are supported:** kept inside the deposit (cumulative), and paid out to a bank
  account monthly or quarterly.
- **Approach:** extend holdings with a deposit schedule (option 1). The other options were a separate
  Deposits section like Loans (rejected: it would rebuild the portfolio totals, history, documents,
  nominee and access rules, and it would put FDs apart from the other investments) and holdings plus
  recurring entries with a few new fields (rejected: confirming against the bank's figure and the
  maturity choice don't fit recurring entries).
- **Behaviour played back and accepted:**
  - Separate FD and RD types.
  - An already-running deposit starts from today's passbook balance.
  - RD instalments post automatically on their due date.
  - The confirm step includes a TDS (tax deducted at source) box.
  - At maturity the owner chooses between paying out to a bank account and renewing.
  - A deposit can be closed early at the amount the bank actually paid.
  - Maturities and waiting interest go into the daily "Coming up" email and onto the dashboard.

## Goals

1. Two holding kinds: `fixed_deposit` (it exists already) and the new `recurring_deposit`.
2. Deposit details on a holding:
   - bank / deposit number
   - start date
   - annual rate
   - compounding
   - maturity date
   - interest mode (kept, paid monthly, paid quarterly)
   - for an RD: the monthly instalment and the account it is debited from
   - for paid-out interest: the account it arrives in
3. A schedule of expected events per deposit: RD instalments, interest dates and the maturity. Each
   event has an expected amount and a status.
4. "Value now" is an estimate: the confirmed balance plus interest accrued since the last confirmed
   interest. It is labelled as an estimate.
5. Confirming an interest event posts the real figure and any TDS.
6. Confirming the maturity posts the real final amount. The owner then pays it out or renews (all of
   it or part of it).
7. Early closure at the amount actually paid.
8. RD instalments post automatically from the existing 15-minute timer, the same way loan EMIs do.
9. Reminders: the daily email digest and the dashboard's "Coming up in 30 days" list.

## Non-goals

- Bank feeds or automatic matching of bank statements.
- Tax reports: no Form 26AS, no interest certificates, no 15G/15H.
- Sweep-in, flexi or tax-saver lock-in rules. Senior-citizen rates are just the rate the owner enters.
- Rebuilding past interest for an already-running deposit.
- Changing how other holdings behave.

## Anti-goals (a failure even if it works)

- **Pretending to know the bank's figure.** Estimates are always marked "≈" and posted interest is
  always the confirmed figure. The site's honesty rule applies to every label.
- **Booking deposit returns as capital gains.** All of a deposit's return is interest income. Nothing
  about deposits ever posts to "Realised gains and losses".
- **Books that disagree with the deposit card.** The deposit's ledger account must always equal
  principal plus confirmed interest, minus anything paid out.
- **Leaking amounts.** Deposits follow the holding visibility and hidden-amount rules exactly.

## How it works

### Data

- **`holding`: new nullable columns, used only by deposit kinds.**
  - `deposit_ref` (bank and number, free text)
  - `start_date`
  - `rate` (percent a year)
  - `compounding` (`quarterly` by default; also `monthly`, `half_yearly`, `yearly`)
  - `maturity_date`
  - `interest_mode` (`kept` | `paid_monthly` | `paid_quarterly`)
  - `instalment` (RD)
  - `pay_account_id` (where the RD is debited from, and where paid-out interest arrives by default)
  - `renewed_from_id` (links a renewal back to the deposit it came from)
  - `closed_on`
- **New table `deposit_event`.**
  - Columns: `household_id`, `holding_id`, `kind` (`instalment` | `interest` | `maturity`),
    `due_date`, `expected_amount`, `status` (`waiting` | `confirmed` | `skipped`), `amount` (the
    confirmed figure), `tds`, `transaction_id`, `trade_id`, `last_error`.
  - It gets RLS the same way the other household tables do.
- **New trade kind `interest`.** It is interest kept inside the deposit. It adds to the holding's
  units and cost like a buy, but it is not money out of the owner's pocket. It has no XIRR flow and it
  counts in `income`.
- **Units for deposits:** one unit equals one unit of currency, so a deposit's units and cost both
  equal its book balance.
- The migration is numbered next after 0028.
- **Existing `fixed_deposit` holdings** with no deposit details keep working as plain holdings. Adding
  details later builds the schedule from that day on.

### Ledger entries

Interest income goes to the existing "Dividends and interest" account (under 4300). Claimable TDS goes
to a new "Tax deducted (claimable)" account under Receivables (1300). Both are created on first use,
the way holdings already create their accounts.

| Event | Entry |
|---|---|
| FD opened / RD instalment | Dr deposit, Cr pay account (recorded as a `buy` trade) |
| Already-running deposit, starting balance | Dr deposit, Cr opening balance equity (a `buy` trade dated the day it is added) |
| Interest kept, gross G, TDS T | Dr deposit G−T, Dr TDS claimable T, Cr interest income G (an `interest` trade of G−T) |
| Interest paid out, gross G, TDS T | Dr bank G−T, Dr TDS claimable T, Cr interest income G (a `dividend` trade) |
| Maturity / early close: bank pays M, deposit book balance B, TDS T | first the difference M+T−B is booked as interest (an `interest` trade; negative when a penalty made it less), then the whole of M leaves the deposit: Dr bank (and/or the new deposit) M, Cr deposit M (a `sell` at cost, so the gain is zero) |
| Renewal of amount R | in the entry above, R goes to the new deposit's account instead of the bank; the new holding gets `renewed_from_id` |

### Schedule and estimates

- **RD instalments:** monthly from the start date until maturity, using the existing
  `recurrence.occurrence` helper so the day of the month holds steady.
- **Interest events:**
  - kept interest: every compounding period from the start date
  - paid monthly: every month
  - paid quarterly: every 3 months
  - plus the maturity, which also settles the interest since the last interest event
- **Expected interest** is always calculated from the latest confirmed balance, never from the
  original principal. A correction at one confirmation therefore carries forward and the estimates
  don't drift.
  - Kept interest: confirmed balance × rate / periods per year, plus pro-rata simple interest on any
    RD instalments made inside the period.
  - Paid-out interest: principal × rate / 12, or / 4.
- **Value now** = confirmed balance + interest accrued pro-rata since the last confirmed interest
  event. It is shown with "≈".
- **The schedule is rebuilt** when the deposit details are edited, or when a confirmation changes the
  balance. Only waiting events are rebuilt; confirmed and skipped events are never touched.

### Confirming

- **Interest and maturity events** are never posted on their own. Once due, they show as "Confirm
  interest" or "Confirm maturity" on the deposit card and in the dashboard's "Coming up" list. Past-due
  events stay waiting until confirmed.
- **The confirm form** pre-fills the date and the expected amount, and has a TDS box (empty means 0).
  For a maturity or early close it also asks:
  - which account receives the money, and
  - how much of it to renew into a new deposit. Renewing asks for the new rate, term and interest
    mode, and the rest goes to the account.
- **RD instalments are automatic.** On their due date the timer posts them through the same path loans
  use, as the household's acting user. A failure keeps `last_error`, and later instalments wait behind
  it, as with loans. The owner can skip an instalment (for example, when the bank missed the debit).
- **Order rule:** existing trades must be entered in date order. Deposit events confirm oldest first,
  so they keep to that rule.

### Access

- **Creating, confirming, skipping and closing** need `transaction.create`, write access to the project
  and the project's full amounts. These are the same checks `add_trade` uses today.
- **Reading deposits** uses the holding visibility rule as it is (`_visible`).
- **The digest** includes deposit items only for people who would see the holding: write access, or
  full amounts in that project. It uses the same mechanism as money-lent items. It inherits the known
  caveat that the digest uses the built-in role map (see the money-lent follow-ups).

### Screens

- **Add/edit holding:** choosing Fixed deposit or Recurring deposit shows the deposit fields. There is
  an "I already have this deposit" switch that asks for today's balance in place of the opening amount
  and the pay-from account.
- **Deposit card** on Investments:

  ```
  SBI FD ·1234          7.10% · matures 14 Mar 2028
  Put in  ₹5,00,000     Value now ≈ ₹5,52,310
  Next interest  31 Mar  ≈ ₹9,120   [Confirm]
  ```

  The detail view lists the schedule (waiting, confirmed, skipped) and has a "Close early" action.
- **Dashboard** "Coming up in 30 days": instalments, interest to confirm and maturities.
- **Copy:** plain words. Use "Confirm interest", not "Accrue", and always "≈" for estimates.

## Testing

- **Unit tests** for the deposit arithmetic:
  - FD kept and paid out
  - RD with instalments inside a period
  - the maturity difference
  - estimates restarting from a corrected balance
- **Integration tests:**
  - every ledger row in the table above balances, and the deposit account equals the card's book
    balance afterwards
  - TDS lands in the claimable account
  - early close with a penalty
  - renewing all of it, and renewing part
  - the RD timer posts and stops behind a failure
  - skipping an instalment
  - editing rebuilds only waiting events
  - a restricted member (no full amounts) can neither see nor confirm deposits
  - deposit items in the digest appear only for people who can see them
- **Screenshots** of the add form, the card and the confirm dialog, in light and dark.

## Calls made after the builder check (my calls; the owner may overrule)

1. **Date order.** RD instalments post automatically, but interest waits for a confirmation, so an
   instalment can already be posted after an interest date that is still waiting. Deposit trades
   (`buy`, `interest`, `dividend`) are therefore exempt from `add_trade`'s "enter trades in date order"
   check. Each one still posts on the event's own date.
   - This is safe because deposits never sell part-way. The only `sell` is the closing one, and that
     still has to be the latest trade.
   - Expected interest uses the confirmed balance as of the event's date.
2. **Value now and net worth** follow the existing split for shares.
   - The Investments page and the portfolio total show the estimate: confirmed balance + accrued
     interest. For a deposit, `_summary` computes the market value this way and bypasses the price
     table. "Unrealised" shows the accrued estimate, and XIRR uses the estimate as its end value.
   - The ledger reports (net worth, balance sheet) show the book balance: principal + confirmed
     interest. This is how holdings already work: the books keep cost, and the Investments page shows
     the value.
   - The anti-goal "books that disagree with the card" means the card's book line ("Put in" plus
     confirmed interest) must equal the ledger account.
3. **Overdue items.** Interest or a maturity that is waiting past its due date appears in every daily
   digest, marked "waiting since <date>", until it is confirmed or skipped. Dashboard "Coming up" also
   shows it at the top. A silently missed maturity is the failure this feature exists to prevent.
4. **Dashboard feed.** A new server-side endpoint lists deposit events due within N days, plus any that
   are overdue. It applies the holding visibility and full-amount rules on the server. The dashboard
   merges it into "Coming up" the same way it merges loans.
5. **Closing.** Confirming the maturity or an early close marks all of the deposit's remaining waiting
   events as skipped and sets `closed_on`. Editing the details rebuilds only waiting events, starting
   from the current confirmed balance.
6. **Renewal.**
   - The new holding is in the same project and currency, starts on the confirmation date and gets
     its schedule built in the same request.
   - A partial renewal is one transaction: the bank leg and the new-deposit leg together.
7. **An RD that is already running** asks for today's balance and the instalment amount. Instalments
   are scheduled from the next due date after today.
8. **Where actions live.** Skip is available on waiting events in the deposit's schedule list. Confirm
   is on the card and in "Coming up".
9. **Small cases.**
   - A skipped event has no trade or transaction.
   - A smaller payout at early close is a negative `interest` trade.
   - Existing `fixed_deposit` holdings that already have trades are left exactly as they are.
   - `recurring_deposit` maps to parent 1200.
   - The kind allowlists, and any check constraint on them, are extended.

## Left to the builder

- The exact module layout. A `services/deposits.py` next to `loans.py` is the obvious place.
- Rounding: to cents with half-up, the same as `loans.money`.
- Labels and microcopy, within the copy rule above.
