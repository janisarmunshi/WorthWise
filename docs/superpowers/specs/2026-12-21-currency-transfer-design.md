# Transfers between currencies — design

Date: 2026-12-21. Status: draft for the owner's approval.

## Why

Someone abroad sends pounds and cedis arrive. Every entry in WorthWise holds one currency, so today
this takes two unrelated entries, and the form tells people to do exactly that. Success means one form,
the real amounts on both sides, and two halves that can never drift apart.

## Decisions made by the owner

- **Approach:** one form saves two linked entries, each balanced in its own currency.
- **Rate cost:** the difference from the day's rate is shown but is not spending.
- **Fee:** the transfer fee is booked to an "Exchange loss and gain" account.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **Two linked entries (chosen)** | Balancing, reports and project privacy keep working; every change must handle both halves |
| Two currencies in one entry | Changes balancing and every report, with much more risk to the figures |
| A shortcut that fills in two plain entries | Small, but one half can be changed and the other left wrong |

## How it is booked

£2,000 sent with a £4 fee, GH₵39,000 arrived:

| Entry | Project | Debit | Credit |
|---|---|---|---|
| Sent (GBP) | Personal | Currency exchange 2,000; Exchange loss and gain 4 | Barclays 2,004 |
| Arrived (GHS) | House in Accra | House account 39,000 | Currency exchange 39,000 |

- **Currency exchange** is a locked equity account. People cannot post to it by hand. Converted to one
  currency, what is left in it is the rate difference. The balance sheet shows it under equity, and cash
  flow shows it under "Owner and opening". It never reaches income, spending or budgets.
- **Exchange loss and gain** is an ordinary expense account, so the fee counts as spending and can have
  a budget. People may also post to it by hand.
- Both accounts are created the first time they are needed, and are found again by a stored key, not by
  name, so renaming is safe. An existing expense account called "Exchange loss and gain" that can be
  posted to is used instead of adding a second.
- The fee is on top of the amount sent, in the sending currency. The form shows the total that left the
  account (£2,004), to match the bank statement.

## The form

The existing Transfer form changes when the two accounts hold different currencies:

- From and To each have an account and a project. An account with no fixed currency also asks for one.
- Date, Sent, Arrived, an optional Fee, and an optional description.
- It shows the rate received, and the day's rate and the cost against it when the rates table has one.
- A transfer in one currency stays as it is today: one entry, one project.

## Rules

1. Both halves are saved together or not at all. They have the same date and are always posted (no drafts).
2. Void, reverse and correct act on both halves, from either one. Correct reopens the transfer form.
3. All of these need the right to change entries in both projects. Otherwise nothing changes, and the
   message says the entry is part of a transfer the person cannot change.
4. A locked date or a completed reconciliation on either half blocks void and correct. Reverse stays
   available for a locked period, as today.
5. Sent and Arrived must be above zero, the fee zero or more, and the two currencies must differ.
6. If a project's own currency differs from its half's currency, the existing rate rule applies: with no
   rate in the table, the save is refused and names the missing rate.
7. No secondary amounts. The server never accepts them on a transfer.

## Privacy

Someone who can open only one of the projects sees only that half:

- They never receive the other half's project, account, currency, amount, fee, rate or entry id. This
  holds for the entry, its history, lists, reports, exports and error messages.
- They do see that the entry is a currency transfer.
- The account list leaves out asset and liability accounts used only in projects they cannot open, and
  an entry of theirs cannot use one. Categories, headings and unused accounts stay listed.
- The default descriptions are neutral ("Currency transfer sent", "Currency transfer received"). A typed
  description goes on both halves, and the form says so when the projects differ.
- Notes, reference and receipt stay on the sending half.

## Data

One migration: a shared transfer id on entries, and a key on the two accounts. Existing entries are
untouched. Backup and restore keep the pairs linked. Restoring an older backup still works.

## Not included

- Secondary amounts, drafts, and repeating transfers between currencies
- Moving money between projects in the same currency
- A fee charged on the receiving side (type what actually arrived)
- Joining two existing entries into a transfer
- Posting the rate difference as a loss or gain

## Tests that must exist

- The worked example gives exactly these balances, and only £4 of spending
- The balance sheet balances with the pair in one currency, in each project, and across both
- A failure in the second half leaves nothing saved
- Void, reverse and correct from each half; refused with rights to only one project; locked; reconciled
- A person with only the cedi project finds no trace of the sending half in any response above
- Secondary amounts and manual posting to Currency exchange are refused
- Backup then restore keeps the pair

## When it ships

Update the article's "as two entries" line, and remove the form's "not supported yet" message.
