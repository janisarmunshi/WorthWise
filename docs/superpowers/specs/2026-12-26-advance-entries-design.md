# Advance entries: received or paid in advance for a later month

## Intent

A person receives money now that belongs to a later month (January's LLA paid on 18 December), or
pays now for a later month (next term's school fees). Today they must record two entries by hand:
the money into a "received in advance" account, then on the 1st of the month a move to income.
They want one entry, like SAP's special G/L indicator A (down payment), with the books right
everywhere: the bank shows the money on the day it moved, and income or spending lands in the month
it belongs to (Budget, reports, averages).

## Decided with the user

- Approach B: one entry; the app makes the second (clearing) entry itself, dated the 1st of the
  chosen month, and keeps both tied together.
- Both directions: received in advance (income) and paid in advance (spending).
- The whole entry is the advance. No part amounts and no spreading over several months: someone who
  received December's and January's money together records two entries.
- An existing posted entry can be turned into an advance through Correct.

## Non-goals

Spreading one payment over several months; advances on recurring templates or imports; part
amounts; changing the clearing entry by itself.

## How it works

**The entry.** The entry form gets "In advance for" with a month (the 12 months after the entry's
own month). It shows when the entry has at least one income or expense line. Opening entries,
transfers between currencies and reversals cannot be advances.

**The lines.** Each income line moves to the system account "Received in advance" (liability) and
each expense line to "Paid in advance" (asset), same direction and amount, secondary (hidden) part
included. Other lines (bank, cash, card) stay as entered. The clearing entry has, for each moved
line, the advance account on the opposite side and the original income or expense account on the
original side, same amounts and hidden parts. Both entries balance.

**The clearing entry.** Same project, currency, payee, counterparty and reference; description
"Advance for <Month YYYY>: <original description>"; date the 1st of the chosen month; posted at the
same moment as the original; carries the original's project rate (so a foreign-currency advance
clears exactly). The receipt stays on the original.

**Drafts.** A draft stores the chosen month; the clearing entry is made when the draft is posted.

**Tied together.**
- Void the original: both are voided (both dates must be unlocked; a reconciled original cannot be
  voided, as today).
- Correct the original: both are voided and the replacement is posted with its own clearing entry
  (or none, if "In advance for" was cleared).
- Reverse the original: both are reversed, linked; the original's reversal on the chosen date, the
  clearing entry's on that date or its own date, whichever is later.
- The clearing entry cannot be voided, corrected or reversed by itself: "This entry comes from an
  advance; change the entry it came from."

**System accounts.** Made on first use and found again by key, like Currency exchange: "Received in
advance" under Liabilities (2000), "Paid in advance" under Assets (1000). Locked: nobody posts to
them by hand. Never hidden from members (automatic accounts).

**Rights.** Whoever may post the original may make the pair. Hidden-amount rules apply to both.

**What reads show.** The original carries the month and the clearing entry's id; the clearing entry
carries the original's id. The Transactions list labels them "Advance for January 2027" and "From
the advance of 18 Dec 2026", each linking to the other.

**Everything else follows from the books.** Budget and its averages count the income or spending
in the chosen month; cash flow counts the money on the day it moved; reports put income and
spending in the chosen month and the advance on the balance sheet until then. Backups carry both
entries and their link.

## Data

Migration 0036: `transaction.advance_month` (date, first of month, nullable; on the original) and
`transaction.advance_of_id` (uuid, nullable, references transaction; on the clearing entry), with
an index on `advance_of_id`.

## Left to the builder

Endpoint shapes (an `advance_month` field on create, edit, correct and read), the exact form
control, and where the pair logic lives (a service beside currency_transfer.py).
