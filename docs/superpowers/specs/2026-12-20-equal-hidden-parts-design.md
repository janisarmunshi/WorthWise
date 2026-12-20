# Primary and secondary amounts, side by side

Date: 2026-12-20. Status: proposed, waiting for the owner's approval.

## Why

An entry line can hold a *secondary* (hidden) part next to its *primary* (visible) part. For example,
a 100 salary can be entered as 70 primary + 30 secondary. Only members with secondary access may see
the secondary part. Today two things go wrong:

- **The secondary part can be worked out.** When an entry hides more on one side than the other, a
  member without access sees visible debits and credits that don't match, and the gap is the hidden
  amount. The entry form only warns about a one-sided split, misses an uneven one, and lets a
  half-split draft be saved.
- **The two parts are not shown as equals.** The form takes a full amount plus an optional
  "primary". Reports show one figure: the full amount with access, the primary amount without.
  Members without access see notes and badges ("Some amounts may be hidden from you", "primary
  view") on every entry in their project.

The owner wants the primary and secondary parts to be two posting fields of their own, each adding
up on its own. A 70 + 30 entry then tallies 70 = 70 in primary, 30 = 30 in secondary and
100 = 100 in total.

## What the owner decided

1. **Never one-sided.** Every save, drafts included, must have the secondary parts on debit lines
   equal the secondary parts on credit lines.
2. **Two fields for everyone.**
   - Every entry line shows Primary and Secondary. With access, the line's total is their sum.
   - Members **with** access see and enter both.
   - Members **without** access see the Secondary field too, but it always reads **0**, and they
     can't fill it in. Their totals are the primary amounts.
   - Nothing else hints at hidden amounts: no notes, no badges.
3. **Reports: every figure column splits into Primary | Secondary | Total.** For example, a monthly
   report shows Jan: Primary, Secondary, Total; Feb: Primary, Secondary, Total; and so on. Without
   access, Secondary shows 0 and Total equals Primary.
4. **The secondary part is never hidden from someone with access.** The reports switch that hides it
   for screen-sharing goes.
5. **Who has access is unchanged.**
   - Owners always have it.
   - An admin sets it per member, and per project as an override (the existing settings).
   - A member's access is decided per project.

## Approaches considered

### For the rule

- **A (chosen): refuse any save with unequal secondary parts.** The server enforces it in the one
  place lines are built; the form also blocks Save.
- **B: refuse only posting, and keep unequal drafts away from members without access.** Rejected: it
  adds a new hidden-draft state to every list, count and report.
- **Form-only check.** Rejected, because saving through the API would get around it.

### For reports

- **A (chosen): every figure column splits into three.** It is consistent and readable across. Wide
  reports (such as twelve months) become three times wider and scroll sideways.
- **B: only the final total column splits.** Rejected: the monthly figures would not show the split,
  and members without access would see an inconsistent layout.

## 1. The rule (server)

- In `build_lines`, the single place new lines are built (create, edit, correct, and opening
  balances, which are always plain): if the sum of
  secondary parts on debit lines differs from the sum on credit lines, answer 422 with
  "the secondary part must be the same on both sides".
  - The message names no figures.
  - A member without access never reaches this check, because entering any secondary part already
    gives them 403 "locked entries" first. Keep that order.
- **Not checked:**
  - Reversals: they mirror their entry's lines, so equal stays equal.
  - Restoring a backup file: old files still load.
- **Live data:** no live entry has a secondary part (checked 2026-12-20), so nothing needs fixing.
- **API:** unchanged. Lines still carry `amount` (total) plus `split_mode` / `split_primary` /
  `split_percent`. The form converts Primary + Secondary into `amount = primary + secondary`,
  `split_mode = absolute` and `split_primary = primary`. A line with no secondary part is sent
  plain, as today.

## 2. Entries (UI)

### Entry form

- Each line has **Primary** and **Secondary** inputs, followed by the line **Total** (read-only,
  their sum). This replaces today's "amount" plus optional "primary" boxes.
  - Secondary is empty or 0 by default.
  - Debit and credit totals at the bottom are shown per column: Primary, Secondary, Total.
- **Without access to the chosen project:** the Secondary input is shown but disabled and reads 0,
  and the line total equals Primary.
- **Blocking problems.** Save is disabled while either is true, with the message shown under the
  lines:
  - Secondary debits ≠ secondary credits: "Secondary amounts must be the same on both sides."
    (This replaces today's one-sided warning.)
  - Posting while primary debits ≠ primary credits: today's "must balance" rule, now on Primary.
    Total then balances too.
- **Duplicating an entry:** for a member with access, the form fills Primary and Secondary from the
  entry. For a member without access, the form fills Primary and leaves Secondary at 0, with no
  notice. Today's "Hidden amounts are not copied." goes.
- **Correcting, editing, voiding, reversing or posting an entry that has a secondary part** stays
  refused for a member without access (403 "locked entries", unchanged). Only duplicating is open
  to them.
- **Auto-fill of the short side** (`rebalance`) fills Primary and Secondary separately. *(My call.)*
- **Transfers** (the simple From / To form) carry one amount and no secondary part, as today.

### Entry list and entry detail

- Each line shows Primary, Secondary and Total. Without access, Secondary reads 0 and Total equals
  Primary.
- The note "Some amounts may be hidden from you." goes.

### Ledger (account history)

- The "primary view" badge goes.
- An account's ledger keeps a single amount and running balance per row: the total with access, the
  primary amount without.
- *Builder's call:* whether the ledger also gets Primary/Secondary columns. Not required.

### Account balances (accounts screen, dashboard)

- One figure: the total with access, the primary amount without.
- Not split into columns.

## 3. Reports

### Which reports split

Each report below shows Primary | Secondary | Total under every figure column it already has:

- trial balance
- profit and loss
- balance sheet
- cash flow statement
- net worth table
- the entries report

A column that already has sub-columns splits each of them. For example, in the trial balance, Debit
and Credit each become Primary | Secondary | Total.

### Trial balance sides (owner's decision)

Each part goes on its own side, by the sign of that part's net figure. One account can show a figure
under both Debit and Credit.

For example, primary net debit 100 and secondary net credit 30 show as:

- Debit: P 100 · S 0 · T 100
- Credit: P 0 · S 30 · T 30

Every column adds up, and Total = Primary + Secondary in each cell. The same rule applies anywhere
a report places a figure on a side by its sign.

### Comparison columns

"Change" and "Change %" are worked out on the Total only, as one column each.

### Percent rows

Percent rows such as "Savings rate %" are worked out for each part, like any other row. A cell is
left blank where its income is 0. *(My call.)*

### Not split

These show a single figure: the total with access, the primary amount without.

- charts: the net worth line, analysis charts, the calendar
- revaluation and exchange-difference reports

### How the figures are worked out

- **Engine.** `ledger_rows` already sums primary amounts in SQL and adds the secondary parts the
  caller may see through `hidden_sums`. Keep the two sums apart:
  - `LedgerRow` carries `primary` and `secondary`.
  - Every figure the statements build is worked out for each part.
  - Total = primary + secondary.
- **Currency conversion** applies to each part separately, using the same rate. Each part is
  rounded, and Total is the sum of the two rounded parts, so the columns always add up across. It
  can differ by 0.01 from converting the full amount. *(My call.)*
- **Without access in a project**, that project's secondary sum is 0 (`hidden_sums` already returns
  nothing for it).
- **Rounding and balance checks**, for example the trial balance's "balanced" flag, are judged on
  the Total.
  - The flag is now shown to everyone, because members without access also get balanced figures (on
    primary).

### Removed from reports

- The note "Some amounts are hidden from you, so totals may not balance."
- The "hide the secondary part" switch and its `primary_only` parameter.

### Exports and printing

CSV, XLSX, PDF and print of reports follow the same columns.

### What stays in the API

The API keeps `restricted: true` on lines and reports. It is set for every line in a project the
member can't see, so it says nothing about a particular entry. Only the UI hints go. *(My call.)*

## 4. What the UI needs to know

- **Projects.** `GET /projects` gains, per project, `full_amounts: true | false` for the signed-in
  member. The entry form uses it to enable or disable Secondary.

## 5. Tests that must exist

- **The 422 rule**, on create, edit and correct:
  - one-sided (100 split 70/30 on the debit only)
  - uneven (30 secondary on the debit, 10 on the credit)
  - drafts as well as posted entries
  - equal parts are accepted
- **A member without access:**
  - entry reads show Secondary 0
  - every split report shows Secondary 0 and Total = Primary
  - their trial balance is balanced on a 70 + 30 entry
- **A member with access:** reports show 70 | 30 | 100, per column, including periods side by side
  and projects side by side.
- **Frontend:**
  - the form computes Total from Primary + Secondary
  - the form blocks unequal Secondary
  - the form disables Secondary without access
  - no hint text appears for a member without access

## Left to the builder

- Header layout for split columns. A two-row header (period or project above, Primary / Secondary /
  Total below) is preferred to flattened labels such as "Jan: Primary".
- How narrow screens show the three inputs on a line.

## Not in scope

- The "locked entries" hint.
- Recurring rules and templates. These hold plain amounts (settled 2026-12-19) and keep one amount
  per line.
