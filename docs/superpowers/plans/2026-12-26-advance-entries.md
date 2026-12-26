# Advance Entries Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One entry marked "In advance for <month>" books the money on its own date against a locked advance account, and the app posts a linked clearing entry on the 1st of that month that moves it to income or spending.

**Architecture:** Two nullable columns on `transaction` (`advance_month` on the original, `advance_of_id` on the clearing entry). A new service `app/services/advance.py` rewrites the original's income/expense lines onto system accounts and builds the clearing entry; the transactions API calls it on create (posted), post, correct, and applies pair rules on void/correct/reverse, like the currency-transfer pair. The form gets a month select; Correct prefills the original income/expense accounts from `advance_source_accounts`.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, Postgres RLS; React + React Query, vitest.

**Spec:** docs/superpowers/specs/2026-12-26-advance-entries-design.md

## Global Constraints

- Services flush, never commit (RLS settings are transaction-local).
- Backend tests: `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise`, `-n 4`.
- No quoted currency codes or locales in frontend/backend source (test_independence).
- System account names exactly: "Received in advance" (liability, heading 2000), "Paid in advance" (asset, heading 1000); keys `advance_received`, `advance_paid`; `system_locked=True`.
- Clearing description exactly: `Advance for <Month YYYY>: <original description>` (e.g. "Advance for January 2027: LLA"); date the 1st of the month.
- Refusal for the clearing entry alone, exactly: "This entry comes from an advance; change the entry it came from."
- Allowed months: the 12 months after the entry's own month.

## Review Focus

1. Foreign-currency advance: the clearing entry carries the original's project rate, so the advance account nets to exactly zero in the project currency (test in Task 2).
2. Hidden (secondary) parts: both entries carry them; a member without hidden access sees only their part in both (test in Task 2).
3. Voiding when the clearing month is locked: refused, nothing changes (test in Task 3).
4. A month not after the entry's month, or more than 12 months later: 422 (test in Task 2).
5. `advance_month` on an entry with no income or expense line, on an opening entry, or on a currency transfer: 422 (test in Task 2).

---

### Task 1: Columns, system accounts, no hand posting

**Files:**
- Create: `backend/migrations/versions/0036_advance_entries.py`
- Modify: `backend/app/models/transaction.py`, `backend/app/services/system_accounts.py`, `backend/app/services/headings.py` (manual-posting guard)
- Test: `backend/tests/integration/test_advance_entries.py` (new), `backend/tests/integration/test_migrations.py` (head bump if it pins the head)

**Interfaces:**
- Produces: `Transaction.advance_month: date | None`, `Transaction.advance_of_id: uuid | None` (FK transaction.id, indexed); `ensure_advance_received(db, household_id) -> Account`, `ensure_advance_paid(db, household_id) -> Account`; keys `ADVANCE_RECEIVED = "advance_received"`, `ADVANCE_PAID = "advance_paid"` in `app/services/headings.py`.

- [ ] Step 1: Test `test_advance_accounts_are_made_once_and_locked` (ensure twice → same id, type liability/asset, system_locked) and `test_nobody_posts_to_advance_accounts_by_hand` (POST /transactions with a line on the advance account → 400).
- [ ] Step 2: Run, expect FAIL (import error / 201).
- [ ] Step 3: Migration 0036 (down drops both columns), model columns, the two ensure functions (pattern of `ensure_currency_exchange`), guard beside `assert_not_exchange`.
- [ ] Step 4: Run tests + `tests/integration/test_migrations.py`, expect PASS.
- [ ] Step 5: Commit.

### Task 2: Make the pair (create, post draft, correct)

**Files:**
- Create: `backend/app/services/advance.py`
- Modify: `backend/app/schemas/transaction.py` (`advance_month: date | None` on TransactionCreate and TransactionUpdate; read fields), `backend/app/api/v1/transactions.py` (create, post, correct, read)
- Test: `backend/tests/integration/test_advance_entries.py`

**Interfaces:**
- Produces: `validate_advance_month(entry_date: date, month: date) -> date` (first of month; 422 "Choose one of the 12 months after this entry's month"); `async make_pair(ctx, txn: Transaction, month: date) -> Transaction` (moves income/expense lines onto the advance accounts keeping direction, amount and hidden part; builds and adds the posted clearing entry with `advance_of_id=txn.id`, project rate copied from `txn`; returns it); read fields `advance_month: str | None` ("YYYY-MM"), `advance_entry_id`, `advance_of_id`, `advance_source_accounts: list[uuid | None]` (parallel to the original's lines: the income/expense account each advance line stands for).
- Eligibility (422 "Only an entry with an income or spending line can be an advance"): at least one income/expense line, not `is_opening`, not a transfer, not a reversal.

- [ ] Step 1: Tests:
  - `test_received_in_advance_lands_in_the_chosen_month`: 18 Dec, bank Dr 10120 / LLA income Cr, `advance_month=2027-01-01` → original lines bank + "Received in advance"; clearing dated 2027-01-01, lines advance Dr 10120 / LLA Cr 10120, description "Advance for January 2027: LLA"; GET /plans for 2026-12 income actual 0 and 2027-01 actual 10120; cash flow December money in 10120.
  - `test_paid_in_advance` (expense → "Paid in advance" asset, clearing on 1st).
  - `test_draft_makes_the_pair_when_posted` (draft keeps the income line; post → pair).
  - `test_correct_turns_a_posted_entry_into_an_advance` (and correcting with no month gives one plain entry).
  - `test_foreign_currency_advance_clears_exactly` (Review Focus 1).
  - `test_hidden_parts_follow_the_advance` (Review Focus 2; a limited member sees only their part in both).
  - `test_advance_month_must_be_one_of_the_next_12` (same month, 13 months → 422; Review Focus 4).
  - `test_only_income_or_spending_entries_can_be_advances` (bank→bank, opening entry, transfer → 422; Review Focus 5).
  - `test_read_links_the_pair` (advance_entry_id / advance_of_id / advance_source_accounts).
- [ ] Step 2: Run, expect FAIL.
- [ ] Step 3: Implement `advance.py`; call `validate_advance_month` + eligibility on create/update/correct; `make_pair` when the entry becomes posted (create posted, post draft, correct). Advance accounts are skipped by the hand-posting guard only inside `make_pair`.
- [ ] Step 4: Run `tests/integration/test_advance_entries.py tests/integration/test_transactions*.py`, expect PASS.
- [ ] Step 5: Commit.

### Task 3: The pair stays together (void, correct, reverse, backup)

**Files:**
- Modify: `backend/app/api/v1/transactions.py` (void, correct, reverse), `backend/app/services/advance.py`, `backend/app/services/backup.py` if columns are listed
- Test: `backend/tests/integration/test_advance_entries.py`, `backend/tests/integration/test_backup_restore.py`

**Interfaces:**
- Produces: `async clearing_of(ctx, txn) -> Transaction | None` (the live clearing entry of an original); `assert_not_clearing(txn)` (409 with the exact refusal).

- [ ] Step 1: Tests:
  - `test_voiding_the_advance_voids_both`.
  - `test_clearing_entry_cannot_be_changed_alone` (void, correct, reverse on the clearing → 409, exact text).
  - `test_correcting_the_advance_replaces_both` (new month → new clearing on the new 1st; old pair void).
  - `test_reversing_the_advance_reverses_both` (original reversed on the chosen date; clearing reversed on the later of that date and its own; the two reversals linked).
  - `test_void_refused_when_the_clearing_month_is_locked` (Review Focus 3).
  - `test_advance_pair_survives_backup_and_restore`.
- [ ] Step 2: Run, expect FAIL.
- [ ] Step 3: Implement the pair rules in the endpoints, reusing the existing checks (status, reversed, reconciled, dates unlocked, `assert_can_touch_amounts`) on both entries before changing either.
- [ ] Step 4: Run the advance and backup tests, then the full backend suite, expect PASS.
- [ ] Step 5: Commit.

### Task 4: Screens and help

**Files:**
- Modify: `frontend/src/lib/api.ts` (Transaction fields, TxnBody `advance_month`), `frontend/src/components/TransactionForm.tsx` (month select "In advance for", shown when a line is on an income or expense account; options "None" + the next 12 months as "January 2027"), `frontend/src/components/Transactions.tsx` (`formFromTransaction` swaps advance lines back to `advance_source_accounts` and sets the month; list labels), `frontend/src/components/TransactionDetail.tsx` (links "Advance entry" / "From the advance"; no Void/Correct/Reverse on a clearing entry, with the refusal text as a note), `frontend/src/lib/info.ts` (`txn.advance` field help, with an example)
- Test: `frontend/src/components/__tests__/` (form and list tests beside the existing transaction tests), `frontend/src/lib/__tests__/infoCoverage.test.ts`

- [ ] Step 1: Tests: the form sends `advance_month: '2027-01-01'`; the select is hidden for a bank-to-bank entry; Correct of an advance shows the LLA account, not "Received in advance", with January chosen; the list shows "Advance for January 2027" and "From the advance of 18 Dec 2026"; a clearing entry's detail offers no Void/Correct/Reverse; `txn.advance` info has what/how/example.
- [ ] Step 2: Run, expect FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run all vitest, `npx tsc -b --noEmit`, `npm run build`, expect PASS.
- [ ] Step 5: Commit.
