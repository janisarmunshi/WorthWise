# WorthWise Phase 1: a ledger you can trust (design)

Date: 2026-10-18. Status: builder-checked, awaiting approval.
Roadmap: `docs/2026-10-18-worthwise-product-roadmap.md`, Phase 1. Decisions approved there:
- Opening balances become real opening entries.
- Heading accounts can't be posted to.
- Only owners set the lock date.

## 1. Intent

WorthWise records money correctly today but doesn't behave like accounting software. A user who
makes a mistake can't fix it. They can't see an account's history. Creating accounts means
inventing codes. Phase 1 fixes this, so any entry can be found, checked and corrected without
rewriting history. It is also the base the Phase 2 financial statements need.

**Who it serves:** the organization owner and admins doing the books, and editors entering day-to-day
transactions. Viewers read ledgers. All existing rules about projects and the primary/shadow split
still apply.

**Success:** the owner of the production household can:
1. Add "Maid's salary" under a household-expenses account without typing a code.
2. Fix the wrongly posted maid's salary entry.
3. Open the Cash on Hand ledger and see a running balance that matches the account balance.

## 2. Goals

1. Automatic account codes and inherited type for sub-accounts.
2. Heading accounts total their children and accept no new postings.
3. Void, correct and reverse posted transactions; edit drafts; keep an audit trail.
4. Account ledger with opening balance, running balance, date range, CSV export and print.
5. Transaction list with search, filters and paging, and a transaction detail view.
6. Richer entry: payee, reference number, notes, one receipt attachment, duplicate, and saved templates.
7. Opening balances as dated opening entries against 3100 Opening Balance.
8. A lock date set by owners, after which locked entries can't be changed.

## 3. Non-goals (later phases)

- Trial balance, balance sheet, profit and loss and other statements (Phase 2).
- Bank reconciliation and statement formats (Phase 3).
- Scheduled and recurring transactions (Phase 4).
- Fixing the shadow-amount leak inside report totals, and project-scoping of accounts (Phase 8). The ledger itself must not leak shadow amounts (section 4.4).
- New layout, routing, dashboard and dark mode (Phase 9). Phase 1 fits into today's tab layout.

## 4. Behaviour

### 4.1 Account codes and types

- **Code becomes optional on create.** If omitted, the server assigns it. The user can still type a code, and the server checks it's unique in the household.
- **Child of a numeric parent.**
  - The step is the place value of the parent's last non-zero digit, divided by 10. Children of 5000 step by 100 (5100, 5200…), children of 5100 by 10 (5110, 5120…), children of 5110 by 1 (5111…).
  - The new code is the lowest unused value parent + step × n, for n = 1 to 9.
  - Parent 5111 has no room left at its own length, so its children use the parent code plus a two-digit suffix: `5111-01`, `5111-02`…
  - The same suffix fallback applies when all nine slots are taken or the parent code isn't numeric.
- **Top-level account (no parent).** The series comes from the type: 1 asset, 2 liability, 3 equity, 4 income, 5 expense. The code is the lowest unused `S100`…`S900` among top-level codes of that series, then `S000-01`… if none are free. *My call:* top-level accounts beyond the seeded one per type are rare. The rule only has to be predictable.
- **Inheritance.** A sub-account takes `type` and `normal_balance` from its parent. Both are ignored if sent. A top-level account still chooses type, and normal balance defaults from type: debit for assets and expenses, credit for the others.
- **Preview.** A new endpoint returns the code the server would assign for a given parent or type. The form shows "Code: 5130 (automatic)" with a "change" link. The server reassigns at save time if two people raced.
- **Unchanged rule:** code, type and normal balance stay non-editable after creation.

### 4.2 Heading accounts

- **A heading account** is any account with at least one active child. It's computed, not stored.
- **New postings are refused.** Creating or editing a transaction with a line on a heading account fails with a clear message naming the account. CSV import and rules fall under the same check.
- **Existing postings stay.** The production household has postings on 5000 Expenses. Its ledger shows them as "direct entries" with a note suggesting moving them with Correct.
- **Balances.** A heading's displayed balance is its own direct balance plus all descendants. The chart of accounts shows heading rows bold, with the rolled-up balance.
- **Pickers** list only posting accounts, with type-ahead search by code and name. Inactive accounts are hidden from pickers.
- **Creating a child under an account with postings is allowed.** It becomes a heading, and its old postings stay as direct entries. *My call:* blocking it would stop the exact "maid's salary under household expenses" case.

### 4.3 Correcting transactions

Statuses stay `draft`, `posted` and `void`.

- **Edit (drafts only).** A draft can be fully edited: date, description, payee, reference, notes, lines and project. A posted entry is never edited in place.
- **Void (posted or draft).**
  - Requires a reason of 1–200 characters.
  - Sets status to `void` and records who voided it, when, and why.
  - A void entry stays visible, struck through, with the reason, and is excluded from balances and reports (already true).
  - A void can't be undone. *My call:* re-entering is clearer than un-voiding.
- **Correct (posted).** One server action, in one transaction:
  - Voids the original with reason "corrected".
  - Creates the replacement from the submitted lines, linked with `replaces_id`.
  - In the UI, Correct opens the entry form pre-filled with the original; saving calls this action.
  - Both entries link to each other in the detail view.
- **Reverse (posted).**
  - Creates a new posted entry on a chosen date, default today: same project and lines, debit and credit swapped, primary/shadow split copied.
  - Linked with `reversal_of_id`, with description "Reversal of: <original description>".
  - The original stays posted, so both appear in ledgers. This is the accountant's method, and the one to use when the original date is locked.
- **Duplicate.** Opens the entry form pre-filled from any entry, dated today. Nothing is linked.
- **Permissions.** All four actions need `transaction.create` and write access to the entry's project. Voiding someone else's entry is allowed for anyone with that access. *My call:* small teams; the audit trail records who did it.
- **Audit trail.**
  - Every create, edit, post, void, correct and reverse writes an `audit_log` row with action, actor, transaction id and a JSON summary of what changed.
  - The detail view shows the history.
  - Needs a `details` JSON column on `audit_log`.

### 4.4 Account ledger

- **Endpoint:** `GET /accounts/{id}/ledger`.
  - Parameters: `date_from`, `date_to` (default: the first entry to today), `project_id` (optional, repeatable), `include_children` (default true for headings).
- **Response:**
  - account summary;
  - `opening_balance`, as of the day before `date_from`;
  - `entries`, each with: transaction id, date, project, description, payee, reference, the other accounts' names (or "Split" when there are several), debit, credit, running balance, status flags (reversal, replacement), and the `restricted` flag;
  - `closing_balance`;
  - debit and credit totals.
- **Only posted entries count.** Voided entries are left out. *My call:* the transaction list shows them.
- **Sign convention:** the running balance follows the account's normal balance, the same as account balances today. Debit-normal is debits minus credits; credit-normal is the reverse.
- **Shadow safety.** For a caller who can't see shadow amounts on a project, that project's entries use the primary amount only, and the opening and running balances are computed from the same visible amounts. The ledger never reveals a hidden figure by subtraction. In that case the closing balance may differ from the chart's balance. The chart shows the same visible balance for those users (section 4.7).
- **Project access.** Callers limited to certain projects see only those projects' entries, and the opening balance is computed from those projects only.
- **Ordering:** by date, then creation time. The response is paged with `limit`/`offset`; the running balance stays correct across pages because the server computes it.
- **UI:**
  - Clicking an account in the chart opens its ledger. Clicking an entry opens its detail.
  - Export CSV: server-side, same filters.
  - Print: a print-friendly layout, which the browser can save as PDF. *My call:* avoids a server PDF library in Phase 1.

### 4.5 Transaction list and detail

- **The list gets filters:**
  - text search over description, payee, reference and notes;
  - date range, account (including descendants), project, status, and an amount range.
- **Paging:**
  - `limit`/`offset`, newest first.
  - The total count comes back in an `X-Total-Count` header, so existing callers of `GET /transactions` keep working.
- **Detail view:**
  - all lines with accounts, debit, credit and the split, plus payee, reference, notes and attachment;
  - links to the replacement, original or reversal;
  - the history;
  - action buttons that respect status and permissions.

### 4.6 Richer entry form

- **Fields:**
  - payee, picked from existing payees or created inline;
  - reference number;
  - notes, using the existing `description` for the title and a new `notes` text field;
  - one attachment.
- **Attachments:**
  - JPEG, PNG or PDF, up to 10 MB, one per transaction in Phase 1.
  - Stored on the server outside the web root, under a per-household directory with random file names.
  - Served only through an authenticated endpoint that applies the same project and permission checks as the transaction.
  - Deleted from disk only when the transaction is deleted, never on void.
  - `attachment_url` holds the internal storage key, not a public address.
- **Templates:**
  - "Save as template" stores a name, project, description, payee and lines without date or amounts. The template's amounts are optional.
  - A template menu on the form fills it in.
  - Templates belong to the household, and anyone who can create transactions can use and manage them.
- **Account pickers** show posting accounts only (section 4.2).
- **Keyboard:** Enter-acts-as-Tab stays, and Ctrl+Enter saves.

### 4.7 Opening balances

- **Account creation.** A non-zero opening balance creates a posted opening entry:
  - Dated on a chosen "as of" date, default today, in a chosen project, defaulting to the first active project.
  - It debits or credits the account by the amount on its normal side, against 3100 Opening Balance.
  - Description "Opening balance".
- **Editing an opening balance.** Changing it on an account voids the old opening entry and creates a new one, through the same path as Correct.
- **Balances.** Account balances and the ledger come from entries only. The `opening_balance` column is kept, but no balance calculation reads it any more.
- **Migration of existing data.** For every account with a non-zero `opening_balance`, the migration creates the opening entry:
  - dated on the account's creation date;
  - in the household's oldest active project;
  - then sets the column to 0.
  - If a household has no project, the migration creates "Personal" first.
  - The migration is idempotent: it records what it created, so a downgrade can remove exactly those entries.
- **Equity account.** If a household lacks 3100 Opening Balance, it is created under 3000 Equity, or top-level if that is missing. The account is system-locked so it can't be deactivated.
- **Visible balances for restricted members** (section 4.4) are computed from visible amounts. Opening entries have no shadow part.

### 4.8 Lock date

- **Setting:** households get `lock_date` (nullable). Only org owners can set or clear it, and every change is audited.
- **Effect:** nothing can create, edit, post, void or correct an entry dated on or before the lock date. That covers the API, CSV import and opening entries. The error message names the lock date.
- **Reverse** stays allowed when its own date is after the lock date. This is the supported way to fix a locked period.
- **UI:** a "Books locked up to <date>" banner on Transactions. The owner sets it from the Projects tab's organization section. *My call:* there is no settings page until Phase 9.

## 5. Data changes

- **`audit_log`:** add `details` (JSONB, nullable) and `transaction_id` (nullable, indexed).
- **`transaction`:**
  - add `notes` (text), `replaces_id` and `reversal_of_id` (nullable self-references);
  - add `voided_at`, `voided_by` and `void_reason`;
  - add `is_opening` (bool, default false).
  - Keep `attachment_url`, and add `attachment_name` and `attachment_type`.
- **`transaction_template`:** `id`, `household_id`, `project_id` (nullable), `name`, `description`, `payee_id`, and `lines` (JSONB: account_id, direction, optional amount, memo). Household RLS like the other tables.
- **`household`:** add `lock_date` (date, nullable).
- **Migration 0007** does the column and table changes. Migration 0008 converts opening balances (section 4.7).
- **Row-level security for new tables:** follow the production rule learned in the rollout. Migrations run as the non-superuser owner under FORCE row-level security, so any data UPDATE or INSERT must lift FORCE inside the transaction, as 0004 now does. The migration tests must include the non-superuser case.

## 6. Constraints

- **Existing rules stay intact:**
  - every posted entry balances;
  - primary + shadow = amount;
  - shadow redaction;
  - project write checks;
  - row-level security;
  - the product-admin act-as audit.
- **No breaking API changes** for current callers: new fields are optional and list responses keep their shape.
- **Production data must survive:** 1 household, 28 accounts, 2 transactions, opening balances on some accounts. The migrations must be tested on a copy of that shape.
- **Numbers:** amounts stay `Numeric(20,4)` in the database and display with 2 decimals (0 for JPY).
- **Stack:** FastAPI, SQLAlchemy async, Alembic, React with TanStack Query, Tailwind. No new heavy dependencies; Python's `csv` module covers export.

## 7. What the builder decides

- Exact endpoint names beyond those given, response field names, and component structure.
- Whether "Correct" is one new endpoint or a parameter on create, as long as it is atomic.
- How the type-ahead account picker is built, within existing dependencies.
- Pagination defaults: 50 per page, maximum 500.

## 8. Acceptance checks

1. **Codes.** Creating a child under 5100 with no code gives 5110, then 5120. Under 5110 it gives 5111. A top-level expense gets the next free `5x00`.
2. **Headings.** A new transaction on 5000 Expenses is refused with a message, and a transaction on 5300 is accepted.
3. **Correcting.**
   - Void needs a reason and removes the entry from balances and the ledger.
   - Correct leaves exactly one posted replacement linked to the voided original.
   - Reverse leaves the account's net movement at zero.
4. **Ledger.**
   - The closing balance equals the account's balance in the chart for a user with full access.
   - For a user without shadow access, no hidden amount can be derived from any figure.
5. **Opening entries.** After migration 0008 every account's balance is unchanged, the books balance, and 3100 Opening Balance holds the offsets.
6. **Lock date.** With a lock date set, editing, voiding or correcting an older entry fails, and a reversal dated after the lock succeeds. Non-owners can't change the lock date.
7. **Attachments.** Another household, or a member without access to the project, gets a 404 for the attachment.
8. **Tests.** All existing tests still pass, and each item above has a test.

## 9. Clarifications from the builder check (all *my calls*)

1. **Balances for restricted members.**
   - Phase 1 makes the shared balance service visibility-aware. For a caller without shadow access on a project, that project's lines count at their primary amount. For a caller limited to some projects, only those projects count.
   - The chart, ledger and envelope budget all use this one service, so they always agree.
   - Report totals elsewhere (net worth, cash flow) stay as they are until Phase 8.
   - Projects are isolated ledgers by design, so a member without access to the project holding an account's opening entry doesn't see that opening balance. This is accepted.
2. **Entries with hidden amounts (user decision, 2026-10-18).**
   - If an entry has a non-zero shadow amount on any line, only callers who can see shadow amounts on that project may Edit, Void, Correct, Reverse or Post it, or reach its receipt. Others get 403 with "locked entries" (wording changed 2026-12-17).
   - Duplicate stays available: it creates a new entry from the visible amounts only.
3. **3100 Opening Balance.**
   - Uses the existing `account.system_locked` flag: it can't be deactivated, re-parented or renamed.
   - Manual posting to it is allowed, as accountants occasionally need.
   - It is a posting account unless someone gives it children.
4. **Editing an opening balance.**
   - The replacement keeps the original entry's date and project unless the user picks new ones in the form.
   - If the original is on or before the lock date, the edit is refused, and the message says to use Reverse on the opening entry instead.
   - The API keeps accepting and returning `opening_balance` for compatibility. On read it returns the amount of the account's current opening entry, or 0. On create and update it drives the opening entry.
   - `current_balance` on a new account still equals that amount.
5. **Code collisions.**
   - "Unused" means unused anywhere in the household, inactive accounts included.
   - A top-level account in a seeded series therefore usually gets `S000-01`, `S000-02`… This is acceptable, since extra top-level accounts are rare.
   - Codes of renamed or deactivated accounts stay reserved.
6. **Headings.**
   - A heading is any account with at least one child, active or not, so deactivating children never makes a parent postable again.
   - Deactivating an account is refused while it has active children or a non-zero balance.
   - In a heading's ledger, descendant lines show their own account name in the "account" column, and the "other accounts" column works as for any entry.
   - Totals include direct entries plus descendants.
7. **Audit rows.**
   - Written in the same database transaction as the change, through the normal row-level-security session.
   - `method` and `path` are the request's; `actor_sub` stays as the actor.
   - Readable by anyone who can read the transaction, under the existing household policy.
8. **Attachments.**
   - Stored under a new setting `WW_ATTACHMENT_DIR`, default `/opt/worthwise/data/attachments`, owned by the service user. It is included in the existing backup step of the runbook.
   - Correct and Duplicate carry the same storage key over. Templates don't carry attachments.
   - Files are never removed from disk in Phase 1, because transactions are only soft-deleted.
   - Attachment access follows project read access. Users are warned in the upload hint that attachments are visible to everyone with access to the project.
9. **Lock date scope.**
   - Applies to drafts too.
   - Create checks the new date. Edit and Correct check both the original and the new date. Void checks the original. Reverse checks only its own new date.
   - Migrations ignore the lock.
10. **Permissions.**
    - Void, Correct, Reverse and Edit need `transaction.create`, plus write access to the project. Viewers don't have this.
    - There is no approval workflow in Phase 1.
    - "Owner" for the lock date means `org_role == "owner"` from the token, the same check used for household creation.
11. **Transaction list compatibility.** Without `limit`, `GET /transactions` keeps returning everything, as today. The new UI always sends `limit=50`.
12. **Migration 0008 safety.**
    - Handles credit-normal accounts by posting on the account's normal side, and includes inactive accounts.
    - Afterwards it checks, per household, that every account balance is unchanged and that total debits equal total credits.
    - Any mismatch fails the whole migration.
13. **Small defaults.**
    - Templates never store shadow amounts.
    - CSV import checks heading and lock rules on every row and rejects the whole file with a list of the failing rows.
    - The ledger running balance is computed in SQL with a window function.

