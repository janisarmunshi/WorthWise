# Global search: design

Date: 2026-12-26. Product: CountPanda (repo `wothWise`). Status: design for owner approval.

## Intent

People want to **find an old payment or loan without knowing which screen it is on**, and
usually remember **the person and roughly the amount**. Today only the Transactions screen
has a search box; the other screens have none. Search must find things across **every
project the person can open**, and must never show anything that person could not already
see on the record's own screen.

## Goals

- One search box available on every app screen.
- Typing `Kofi 500` finds records about Kofi with an amount near 500.
- Results grouped by kind, newest first, each labelled with its project.
- Clicking a result opens that record on its own screen.
- Every result follows exactly the visibility rule its own screen uses today.

## Non-goals

- Vault items are not searched at all (secrets; `details` may hold sensitive text).
- Members, rules, budgets, instruments, reports, imports, activity log: not searched.
- No typo tolerance, no search index, no currency conversion of the typed amount.
- No search on the public pages.

## Anti-goals (failure even if it "works")

- Search reveals that something exists which the person cannot open: no result, no count, no
  "1 hidden result" line.
- A typed amount matches the hidden part of a split for someone who cannot see hidden parts.
- An account code, a hidden payee name or a private account name appears in results for
  someone whose screens hide it.
- Results show more of an amount than the record's own screen shows.
- Typing feels slow (the box waits ~300 ms after typing stops, like Transactions does).

## Approaches considered

1. **One search endpoint on the server (chosen by the owner).** One request checks each kind
   of record with the same privacy filter its list endpoint uses and returns grouped results.
   One place to test for leaks; fast at current size.
2. App calls each existing list endpoint and filters on the device. Little server work, but
   most lists have no search, so every search downloads whole lists; slow on phones.
3. A separate search index. Typo tolerance and scale, but a second copy of names and amounts
   that every privacy rule would have to be rebuilt for. Biggest leak risk; scale not needed.

## How it works

### Reading the query

- Split on spaces. A token that is a number (digits with optional `,` thousands separators and
  one `.` decimal point, optionally with a leading currency sign such as ₵ ₦ ₹ $ £ € or a
  3-letter code joined to it) is an **amount**; everything else is a **word**.
- Words: every word must match somewhere in the record's name fields (AND across words, case
  insensitive, `%`/`_` escaped like the Transactions search does).
- Amount: matches when a record's amount is within **±10%** of the typed number, in the
  record's own currency. More than one number: use the first, treat the rest as words.
- Only an amount, no words: allowed (finds everything near that amount).
- Minimum: one word of 2+ characters, or one amount. Otherwise return empty groups.
- Max query length 200 characters (same as Transactions).

### What is searched, and the rule for each

| Kind | Words match | Amount matches | Visibility rule (reuse exactly) |
|---|---|---|---|
| Transactions | description, counterparty, payee name, reference, notes | line amounts, via the existing `_amount_match` (hidden parts only count for people who see them) | household + not deleted + `accessible_project_ids()`; amounts shown as `TransactionLineRead.from_line` masks them |
| Loans | name, lender | principal, EMI | the loans list's `_visible` (`can_access_project` and (`transaction.create` or `sees_full_amounts`)) |
| Money lent | person, notes | entry principal | the lendings list's `_visible` (`sees_item_in`) |
| Recurring entries | name, description, notes, payee name | line amounts | needs `transaction.create`, then `can_access_project` (so viewers and nominees get none) |
| Deposits and holdings | name, symbol, deposit reference, notes | deposit instalment, trade amounts | the holdings list's `_visible` |
| Accounts | name (code only for people who `sees_all_projects`) | none | active only; drop `hidden_account_ids(ctx)`; never return a code to someone `shown_code` blanks it for |
| Payees | name | none | drop `hidden_payee_ids(ctx)` |
| To-dos | title, notes, folder name | none | `todo_access.visible_folders` (Only-me folders only for their creator); none in nominee mode |

Nominee mode (`X-Nominee-For`) is allowed and gets exactly what the screens give a nominee:
no to-dos, no recurring entries, full-amount rule for loans/lent/holdings.

A transaction found by payee name is already safe: if the person can open the transaction's
project, that payee is not hidden from them. Payee and account groups still apply their own
hidden-name filters.

### The endpoint

- `GET /api/v1/search?q=…` (household required, same auth as other app endpoints).
- Returns groups in this order: transactions, loans, money lent, recurring, deposits and
  holdings, accounts, payees, to-dos. Each group holds up to **8** results, newest first
  (by date where the record has one, else by name), and a `more` flag computed only from
  records the person can see.
- Each result: kind, id, title, a short subtitle (date, project name, amount and currency as
  the record's screen would show it), and what the app needs to open it.
- Transactions group: when `more` is true the app offers "See all in Transactions", which opens
  the Transactions screen with the same words in its search box.

### In the app

- A search button in the top bar just before quick add, shown whenever someone is signed in to
  an organisation, including nominee mode. Keyboard: `/` or `Ctrl+K` opens it.
- It opens a panel (full screen on phones) with the box, grouped results, and keyboard up/down
  and Enter. Empty and no-result states say what to type (for example "Try a name and an
  amount, like Kofi 500").
- Clicking a result opens it on its screen: transactions via the existing `useTxnNav` request;
  loans, money lent, deposits/holdings, recurring entries and to-dos need the same kind of
  "open this id" request their screens can take (they keep local open state today); an account
  opens Transactions filtered to that account; a payee opens Transactions with the payee's
  name in the search box.

## Settled after the builder check (designer's calls, owner to confirm)

1. **Kinds with no amount** (accounts, payees, to-dos) match on words only and ignore a typed
   amount, so `Kofi 500` still shows the payee Kofi. With no words at all (amount only), those
   kinds return nothing.
2. **Amount-only searches** are allowed. To keep them quick as data grows, the transactions
   check looks at the newest 5,000 matching entries at most; the decrypting step in
   `_amount_match` only ever runs on lines the person already sees in full.
3. **"Up to 8" and `more` use the full visibility rule**, not just project access: each kind
   fetches candidates newest first in batches, applies its screen's helper (the Python
   `_visible`, `hidden_*_ids`, `visible_folders`), and stops at 9 visible. `more` is true only
   when a 9th visible record exists. Correct over clever.
4. **Amounts compare as plain numbers in each record's own currency** (no conversion, as in
   the non-goals); the subtitle always shows the currency. Someone who sees primary amounts
   only sees the primary amount in the subtitle, as on the screen.
5. **Opening a result in another project:** an "open" request shows that record directly by
   id, whatever the screen's filters, project selector or page; the screen clears its search
   and filters so the list around it makes sense. Transactions loads the entry by id if it is
   not in the loaded page.
6. **Nominee mode:** to-dos and recurring entries come back as empty groups (not errors, not
   missing keys).
7. **Recurring entries:** the rule is the recurring list endpoint's own check
   (`api/v1/recurring.py` list: `transaction.create`, then `can_access_project`). It is moved
   into one shared function used by both the list and search, not written twice.

## Constraints

- Every privacy check reuses the existing helper named in the table; no new visibility logic.
- Hidden amounts are never decrypted for someone who cannot see them (reuse `_amount_match`).
- Tests for each kind prove the leak cases: a member without the project finds nothing; a
  view-only member cannot match a hidden part by amount; another member's Only-me to-do is not
  found; hidden payees, private account names and codes do not appear; nominee mode gets no
  to-dos or recurring entries.
- Honest wording: the panel says search covers "entries, loans, money lent, recurring entries,
  deposits, accounts, payees and to-dos"; it does not claim to search everything.

## Left to the builder

- Exact SQL per kind and whether the eight queries run one after another or together.
- The panel's layout and styling within the current app look (Bamboo pop light, violet dark).
- How each screen accepts an "open this id" request (one shared store or one per screen).
- Whether a result's subtitle shows the account name for transactions.
