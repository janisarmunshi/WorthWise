# Credit card payments in the morning email (short design)

**Intent.** People with a card account want the morning reminder email to warn them before the card
payment falls due (the user's card is due on the 5th), without making a recurring entry just to get
a reminder. Today the card's due day, statement day and minimum percentage drive only a Dashboard card.

**Decided with the user.** The line shows what was owed at the statement date (what the bank asks
for), less what has been paid since. Approach: work it out from the books each morning (no stored
statements: they would duplicate the ledger and go stale when older entries are corrected).

**Design (approved).**
1. Statement date: the last statement day before the due date (statement 20, due 5 → 20 Dec for 5 Jan).
   A statement day beyond a month's length means that month's last day; so does a due day.
2. Statement amount: the card's balance owed at the end of the statement date.
3. Paid since: payments and refunds onto the card after the statement date up to today. Left =
   statement − paid; no line when nothing is left.
4. When: the due date falls inside the person's reminder window; still unpaid after it, the line
   stays up to 7 days marked "overdue since …" (the to-do rule).
5. Minimum: left × the card's minimum percentage, rounded down to whole cents, when one is set.
6. No statement day: the line shows "owed" (today's balance) instead.
7. Who: only people who can open every project; amounts as their balance view allows (someone
   without hidden amounts gets their visible part only).
8. Not included: paying the card; emails at other times.

Line: `- Fri 05 Jan: Visa payment due (Card), statement 3,200.00 GHS, paid 1,000.00, left 2,200.00, minimum ≈ 110.00`
(paid shown only when there was a payment). A card used in several currencies gets one line per
currency still owed; a currency paid off, or bought in only after the statement, drops out.

**Non-goals.** Paying the card, card screens, new settings, stored statements.

**Approaches considered.** (A) compute from the ledger each morning — chosen; (B) save a snapshot at
each statement day — rejected: duplicates the ledger and goes stale on corrections.

**Left to the builder.** Where the helpers live (a `card_dues` service beside `reminders`), the exact
queries, and test fixtures.
