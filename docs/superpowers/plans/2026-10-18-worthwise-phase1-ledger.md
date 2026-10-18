# WorthWise Phase 1 (Ledger You Can Trust) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make WorthWise's ledger professional: automatic account codes, heading accounts, void/correct/reverse with audit, account ledgers, searchable transactions, richer entry with attachments and templates, opening balances as entries, and an owner-set lock date.

**Architecture:** Backend-first in FastAPI. Small focused services for codes, headings, visibility-aware balances, lock checks, transaction lifecycle, ledger, templates and attachments, each with its own router module or a section of an existing one. Two Alembic migrations: 0007 for schema, 0008 to convert opening balances. Then two frontend tasks on the existing tab layout. Every behaviour is pinned by an integration test against Postgres.

**Tech Stack:** FastAPI, SQLAlchemy 2 async, Alembic, Postgres 16 with FORCE row-level security, pytest; React 19 + TypeScript, TanStack Query, Tailwind, vitest.

**Spec:** `docs/superpowers/specs/2026-10-18-worthwise-phase1-ledger-design.md` (section 9 holds binding clarifications). Roadmap: `docs/2026-10-18-worthwise-product-roadmap.md`.

## Global Constraints

- **Existing rules stay intact:**
  - every posted entry balances;
  - `primary_amount + shadow_amount = amount`;
  - shadow redaction (`TransactionLineRead.from_line`);
  - `ctx.require_project_write`;
  - row-level security on every household table;
  - the product-admin act-as audit.
- **No breaking API changes.** New request fields are optional. `GET /transactions` without `limit` returns everything, as today. `AccountRead.opening_balance` stays in responses.
- **Money:** `Numeric(20,4)` in the database; displayed with 2 decimals (0 for JPY).
- **Migrations:**
  - Guarded and re-runnable, recording created objects in `_ww_migration_created`, in the style of 0004–0006.
  - Any data `UPDATE`/`INSERT` on a FORCE-RLS table runs between `ALTER TABLE … NO FORCE ROW LEVEL SECURITY` and `… FORCE …` inside the migration, as `0004_central_iam.py` does.
  - Each migration test also runs the chain as a non-superuser owner, like `test_placeholder_backfill_as_non_superuser_owner_under_forced_rls`.
- **Tests:**
  - Backend integration tests use `tests/integration/helpers.py` (`dev(sub, org, role)`, `auth(...)`, `API`) and the `env` fixture.
  - Run with: `cd backend && WW_TEST_DATABASE_URL="postgresql+asyncpg://worthwise:worthwise@localhost:5442/worthwise" WW_MASTER_KEY=<32-byte base64> .venv/Scripts/python.exe -m pytest -q`.
  - Frontend: `cd frontend && npx vitest run && npm run build`.
- **Permissions** (from `app/core/security.py` `DEV_ROLE_PERMISSIONS`):
  - Account create and edit need `project.manage` (owner/admin).
  - Transaction actions need `transaction.create` plus project write.
  - The lock date needs `org_role == "owner"`.
- **No new heavy dependencies.** CSV export uses Python's `csv` module. PDF is the browser printing a print stylesheet.
- **Commits:** conventional messages ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `feat/phase1-ledger`.

## Review Focus

1. **Restricted members never learn hidden amounts.** A member without shadow access must not derive a shadow figure from any ledger, chart balance, running balance, CSV export or audit `details`. Pinned in Tasks 4, 7 and 5.
2. **Production data survives 0008 unchanged.** Every account balance and the household's debit/credit totals must be identical before and after. That includes credit-normal accounts with opening balances, inactive accounts, and a household with no project. Pinned in Task 6.
3. **Lock date can't be bypassed.**
   - Through CSV import, the opening-balance edit, Correct moving an entry out of a locked period, or posting a locked draft.
   - Reverse dated after the lock date stays allowed.
   - Pinned in Tasks 3 and 5.
4. **Two people creating sub-accounts at once** under the same parent both succeed with different codes. A unique-violation retry is pinned in Task 2.
5. **Attachments can't be fetched across households or projects** by guessing ids, and path traversal in the uploaded file name is impossible. Pinned in Task 9.

---

### Task 1: Schema migration 0007 and models

**Files:**
- Create: `backend/migrations/versions/0007_phase1_ledger.py`
- Create: `backend/app/models/transaction_template.py`
- Modify:
  - `backend/app/models/transaction.py` (new columns)
  - `backend/app/models/audit_log.py` (`details`, `transaction_id`)
  - `backend/app/models/household.py` (`lock_date`)
  - `backend/app/models/__init__.py` (export the template model)
  - `backend/app/db/rls.py` (add `transaction_template` to household-scoped tables)
- Test: `backend/tests/integration/test_migrations.py`

**Interfaces:**
- **Produces:**
  - `Transaction` gets:
    - `notes: str | None`
    - `replaces_id: uuid.UUID | None` and `reversal_of_id: uuid.UUID | None` (both FK `transaction.id`, `ON DELETE SET NULL`)
    - `voided_at: datetime | None`, `voided_by: uuid.UUID | None` (FK `app_user.id`), `void_reason: str | None` (max 200)
    - `is_opening: bool` (default False)
    - `attachment_name: str | None` (255) and `attachment_type: str | None` (100)
  - `AuditLog` gets `details: dict | None` (JSONB) and `transaction_id: uuid.UUID | None` (indexed, no FK).
  - `Household.lock_date: date | None`.
  - `TransactionTemplate` columns: `id`, `household_id`, `project_id` (nullable), `name` (200), `description`, `payee_id` (nullable), `lines` (JSONB), plus timestamps. RLS uses the household policy via `household_scoped_policy_sql`.

- [ ] **Step 1: Write the failing test**

```python
REV_0006 = "0006_household_is_active"

def test_phase1_schema_and_downgrade(db_url):
    cfg = _cfg()
    command.upgrade(cfg, "head")
    eng = create_engine(db_url)
    try:
        insp = inspect(eng)
        tcols = {c["name"] for c in insp.get_columns("transaction")}
        assert {"notes", "replaces_id", "reversal_of_id", "voided_at", "voided_by",
                "void_reason", "is_opening", "attachment_name", "attachment_type"} <= tcols
        assert {"details", "transaction_id"} <= {c["name"] for c in insp.get_columns("audit_log")}
        assert "lock_date" in {c["name"] for c in insp.get_columns("household")}
        assert insp.has_table("transaction_template")
        assert _policies(eng).get("transaction_template") == 1
        command.downgrade(cfg, REV_0006)
        insp = inspect(eng)
        assert not insp.has_table("transaction_template")
        assert "notes" not in {c["name"] for c in insp.get_columns("transaction")}
        command.upgrade(cfg, "head")
    finally:
        eng.dispose()
```
Also extend `test_placeholder_backfill_as_non_superuser_owner_under_forced_rls` so it still reaches head. It already upgrades to head, so it only has to pass.

- [ ] **Step 2: Run it to verify it fails**
Run: `pytest tests/integration/test_migrations.py -k "phase1_schema" -q`. Expected: FAIL. The columns are missing.

- [ ] **Step 3: Write `0007_phase1_ledger.py`** (`down_revision = "0006_household_is_active"`) and the model changes.
  - Use guarded `add_column` and `create_table` with marker records, as in 0004.
  - RLS on the new table via `household_scoped_policy_sql("transaction_template")`.
  - Grant `ww_app` SELECT/INSERT/UPDATE/DELETE on the new table when the role exists, as 0004 does.
  - `downgrade()` removes only recorded objects.

- [ ] **Step 4: Run the migration tests and the full suite.** Expected: all pass.

- [ ] **Step 5: Commit** `feat(db): 0007 phase-1 ledger schema (void/correct/reverse links, audit details, lock date, templates)`

---

### Task 2: Automatic account codes and inherited type

**Files:**
- Create: `backend/app/services/account_codes.py`
- Modify: `backend/app/schemas/account.py`, `backend/app/api/v1/accounts.py`
- Test: `backend/tests/test_account_codes.py` (pure), `backend/tests/integration/test_accounts_api.py` (new)

**Interfaces:**
- **Produces:**
  - `next_child_code(parent_code: str, used: set[str]) -> str`
  - `next_top_level_code(series: str, used: set[str]) -> str`, where `series` is one of "1"–"5"
  - `SERIES_BY_TYPE: dict[AccountType, str]` = asset→"1", liability→"2", equity→"3", income→"4", expense→"5"
  - `DEFAULT_NORMAL_BALANCE: dict[AccountType, NormalBalance]` = asset/expense→debit, liability/equity/income→credit
  - `AccountCreate.code: str | None` and `AccountCreate.normal_balance: NormalBalance | None`. When a parent is set, `type` and `normal_balance` are taken from the parent and ignored if sent.
  - `GET /accounts/next-code?parent_account_id=…` or `?type=…` returns `{"code": "5130"}`.

- [ ] **Step 1: Write failing pure tests** in `tests/test_account_codes.py`:

```python
def test_child_codes_follow_place_value():
    assert next_child_code("5000", {"5000", "5100", "5200"}) == "5300"
    assert next_child_code("5100", {"5100"}) == "5110"
    assert next_child_code("5100", {"5100", "5110"}) == "5120"
    assert next_child_code("5110", {"5110"}) == "5111"

def test_child_suffix_fallback():
    assert next_child_code("5111", {"5111"}) == "5111-01"
    full = {"5000"} | {f"5{i}00" for i in range(1, 10)}
    assert next_child_code("5000", full) == "5000-01"
    assert next_child_code("CASH", {"CASH", "CASH-01"}) == "CASH-02"

def test_top_level_codes():
    assert next_top_level_code("5", {"5000"}) == "5100"
    used = {"5000"} | {f"5{i}00" for i in range(1, 10)}
    assert next_top_level_code("5", used) == "5000-01"
```

- [ ] **Step 2: Run them.** Expected: FAIL (module missing).

- [ ] **Step 3: Implement both functions** in `account_codes.py`.
  - The step for a numeric parent is `10 ** (k - 1)`, where `k` is the number of trailing zeros. Candidates are `parent + step * n` for n = 1 to 9, keeping the same length.
  - With zero trailing zeros, or when no candidate is free, or when the parent isn't purely digits, use the lowest free `f"{parent}-{n:02d}"` for n = 1 to 99.
  - The top-level candidates are `f"{series}{n}00"` for n = 1 to 9, then `f"{series}000-{n:02d}"`.
  - Use all household codes, inactive accounts included (spec 9.5).

- [ ] **Step 4: Write failing integration tests** in `tests/integration/test_accounts_api.py`, as owner on a fresh org:
  - `test_child_account_gets_next_code_and_inherits_type`: POST under 5100 with no code, type or normal balance gives code `5110`, `type == "expense"`, `normal_balance == "debit"`. A second POST gives `5120`.
  - `test_explicit_code_still_allowed_and_unique`: code `"7777"` gives 201; again gives 409.
  - `test_next_code_preview`: `GET /accounts/next-code?parent_account_id=<5100 id>` gives `{"code": "5110"}`.
  - `test_concurrent_children_get_distinct_codes`: two `asyncio.gather` POSTs under 5100 both return 201 with different codes.

- [ ] **Step 5: Implement in `accounts.py`.**
  - Load the household's codes and the parent.
  - Assign the code when it is missing.
  - On `IntegrityError` from the unique `(household_id, code)` constraint, recompute and retry up to 3 times inside a savepoint. If the user supplied the code, return 409 without retrying.
  - Add the `next-code` route before `/accounts/{account_id}` routes.
  - Top-level create requires `type`; `normal_balance` defaults from `DEFAULT_NORMAL_BALANCE`.

- [ ] **Step 6: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 7: Commit** `feat(accounts): automatic codes and inherited type for sub-accounts`

---

### Task 3: Heading accounts and the lock-date guard

**Files:**
- Create: `backend/app/services/headings.py`, `backend/app/services/locks.py`
- Modify:
  - `backend/app/api/v1/transactions.py` (create and post)
  - `backend/app/api/v1/imports.py` (confirm)
  - `backend/app/api/v1/accounts.py` (deactivation guard)
  - `backend/app/api/v1/households.py` (lock endpoints)
  - `backend/app/schemas/account.py` (`is_heading`)
- Test: `backend/tests/integration/test_headings_and_lock.py`

**Interfaces:**
- **Produces:**
  - `async heading_ids(db, *, household_id) -> set[uuid.UUID]`: accounts with at least one child, active or not.
  - `async assert_posting_accounts(db, *, household_id, account_ids: Iterable[uuid.UUID]) -> None`: raises HTTP 400 with `detail` = `"'<code> <name>' is a heading account; post to one of its sub-accounts"`.
  - `async get_lock_date(db, *, household_id) -> date | None`.
  - `assert_unlocked(lock_date: date | None, *dates: date) -> None`: raises HTTP 409 with `detail` = `"books are locked up to <YYYY-MM-DD>"` if any date is on or before the lock date.
  - `PUT /households/current/lock-date` with body `{"lock_date": "YYYY-MM-DD" | null}`: owners only (403 otherwise). Returns `{"lock_date": …}`. `GET /households/current/lock-date` is available to any member.
  - `AccountRead.is_heading: bool`.

- [ ] **Step 1: Write failing tests:**
  - `test_heading_refuses_new_postings`: a posted transaction with a line on 5000 Expenses gives 400 with "heading account" in the detail. On 5300 it gives 201.
  - `test_import_rejects_heading_rows`: confirm import with a row on 5000 gives 400. The detail lists the failing row, and no transactions are created.
  - `test_deactivate_refused_with_active_children_or_balance`: PATCH `is_active=false` on 5000 gives 400. On a leaf with a posted balance, 400. On an empty leaf, 200.
  - `test_child_under_account_with_postings_allowed`: create a leaf, post to it, then create a child under it. The child gets 201, and the old posting still counts in the parent's balance.
  - `test_lock_date_owner_only`: PUT as admin gives 403. As owner it gives 200. GET as a viewer shows the date.
  - `test_lock_blocks_create_post_and_import`:
    - With the lock at 2026-01-31, creating a posted transaction dated 2026-01-15 gives 409.
    - Posting a draft dated 2026-01-10 gives 409.
    - An import row dated 2026-01-20 gives 409.
    - Dated 2026-02-01, the transaction gives 201.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement the services.**
  - Call `assert_posting_accounts` and `assert_unlocked` in `create_transaction`, `post_transaction` and `confirm_import`. Import checks every row first and collects the failures into one 400 or 409. Nothing is written on failure.
  - Add the deactivation guard in `update_account`.
  - Set `is_heading` in the list and read responses.

- [ ] **Step 4: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 5: Commit** `feat(ledger): heading accounts and owner lock date`

---

### Task 4: Visibility-aware balances and the rolled-up chart

**Files:**
- Modify:
  - `backend/app/services/balances.py`
  - `backend/app/api/deps.py` (`RequestContext.balance_view()`)
  - `backend/app/api/v1/accounts.py`
  - `backend/app/services/envelope.py`, `backend/app/services/budgets.py` (pass the view)
- Test: `backend/tests/integration/test_balance_visibility.py`

**Interfaces:**
- **Produces:**
  - `@dataclass(frozen=True) class BalanceView: project_ids: frozenset[uuid.UUID] | None; full_amount_project_ids: frozenset[uuid.UUID] | None`.
    - `None` for `project_ids` means all projects.
    - `None` for `full_amount_project_ids` means full amounts everywhere.
  - `RequestContext.balance_view() -> BalanceView`, built from `accessible_project_ids()` and `can_view_shadow(project_id)`.
  - Optional `view: BalanceView | None = None` on `compute_account_balances`, `compute_account_activity` and `compute_balances_as_of`. A line's counted amount is `amount` if its project is in `full_amount_project_ids` (or that is `None`), else `primary_amount`. Lines outside `project_ids` are skipped.
  - `rollup(accounts: list[Account], own: dict[uuid.UUID, Decimal]) -> dict[uuid.UUID, Decimal]`: each account's own balance plus all its descendants'.

- [ ] **Step 1: Write failing tests:**
  - `test_restricted_member_balance_uses_primary_only`:
    - The owner posts 1000 to Food from Cash, split primary 600.
    - An editor without shadow access sees Food `current_balance == 600`, and the owner sees 1000.
    - The editor's response text contains no `"1000"` for that account.
  - `test_project_limited_member_sees_only_their_projects`: postings in projects A and B. A member with access to A only sees balances from A only.
  - `test_heading_balance_rolls_up`: 5300 has 100 and 5400 has 50, so 5000 shows 150 plus any direct postings.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - Use `case(...)` on `Transaction.project_id` to pick `amount` or `primary_amount` inside the existing grouped queries.
  - `list_accounts` uses `ctx.balance_view()` and `rollup`.
  - Envelope and budgets pass `ctx.balance_view()` through their callers.
  - `reports.py` stays unchanged (Phase 8, spec section 3).

- [ ] **Step 4: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 5: Commit** `feat(balances): visibility-aware balances and heading roll-up`

---

### Task 5: Transaction lifecycle (edit draft, void, correct, reverse) with audit

**Files:**
- Create: `backend/app/services/txn_lifecycle.py`, `backend/app/services/txn_audit.py`
- Modify: `backend/app/api/v1/transactions.py`, `backend/app/schemas/transaction.py`
- Test: `backend/tests/integration/test_txn_lifecycle.py`

**Interfaces:**
- **Consumes:**
  - `assert_posting_accounts`, `get_lock_date` and `assert_unlocked` (Task 3).
  - Columns from Task 1.
- **Produces:**
  - `async record(ctx, *, action: str, txn: Transaction, details: dict) -> None`:
    - Inserts an `AuditLog` row in the request's own session.
    - Actions: `txn.create`, `txn.edit`, `txn.post`, `txn.void`, `txn.correct`, `txn.reverse`.
    - `details` never contains `shadow_amount` or a full `amount` for a line that has a shadow part: it records line count, accounts and primary amounts only.
  - `PATCH /transactions/{id}` with `TransactionUpdate` (all fields optional, `lines` replaces all lines). Drafts only, 409 otherwise.
  - `POST /transactions/{id}/void` with body `{"reason": str}` (1–200 characters). Refused with 409 if already void.
  - `POST /transactions/{id}/correct` with a body shaped like `TransactionCreate`. Returns the new transaction, whose `replaces_id` points to the original.
  - `POST /transactions/{id}/reverse` with body `{"date": "YYYY-MM-DD" | null}`. Returns the new posted transaction with `reversal_of_id` set.
  - `GET /transactions/{id}/history` returns a list of `{action, actor_sub, created_at, details}`.
  - `TransactionCreate` and `TransactionRead` gain `notes`, `payee_id` and `payee_name` (read only). `TransactionRead` also gains `replaces_id`, `reversal_of_id`, `replaced_by_id` (computed), `voided_at`, `void_reason`, `is_opening`, `attachment_name` and `has_attachment`.
  - `has_hidden_amounts(txn) -> bool`: any line with `shadow_amount > 0`.

- [ ] **Step 1: Write failing tests:**
  - `test_edit_draft_only`: PATCH a draft's description and lines gives 200. PATCH a posted entry gives 409.
  - `test_void_requires_reason_and_removes_from_balance`: no reason gives 422. With a reason gives 200, Food's balance returns to its earlier value, and history ends with `txn.void`.
  - `test_correct_is_atomic`:
    - After Correct, the original is void with reason `"corrected"`, and exactly one posted transaction has `replaces_id` equal to the original.
    - A Correct body that doesn't balance gives 422, and the original stays posted.
  - `test_reverse_nets_to_zero`: after Reverse, Food's balance equals its pre-transaction value, and both transactions are posted.
  - `test_restricted_member_cannot_void_correct_or_edit_hidden_entry`: an editor without shadow access gets 403 on void, correct and edit for an entry with a shadow part, and 200 on reverse.
  - `test_lock_scope`, with the lock at 2026-01-31:
    - Void of an entry dated 2026-01-15 gives 409.
    - Correct of an entry dated 2026-02-10 to a new date of 2026-01-20 gives 409.
    - Reverse of an entry dated 2026-01-15 with `date` 2026-02-05 gives 200.
    - PATCH of a draft dated 2026-01-10 gives 409.
  - `test_audit_details_hide_shadow`: as the owner, the history for a split entry contains no shadow figure.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - Each endpoint loads the transaction (household-scoped), then checks `transaction.create`, project write, `has_hidden_amounts` against `ctx.can_view_shadow`, the lock dates per spec 9.9, and heading accounts. Then it writes and audits, all in one request transaction.
  - Correct reuses the create path's line-building code: factor it into `build_lines(payload_lines) -> list[TransactionLine]` in `txn_lifecycle.py`.
  - Reverse copies `amount`, `split_mode`, `primary_amount` and `shadow_amount` with the direction swapped, and the description is `"Reversal of: <original description or ''>"`.
  - Also call `record(..., "txn.create")` in `create_transaction` and `"txn.post"` in `post_transaction`.

- [ ] **Step 4: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 5: Commit** `feat(transactions): edit drafts, void with reason, correct, reverse, audit history`

---

### Task 6: Opening balances as entries (API and migration 0008)

**Files:**
- Create: `backend/app/services/opening.py`, `backend/migrations/versions/0008_opening_entries.py`
- Modify:
  - `backend/app/api/v1/accounts.py`
  - `backend/app/services/balances.py` (stop adding `account.opening_balance`)
  - `backend/app/schemas/account.py`
- Test: `backend/tests/integration/test_opening_entries.py`, `backend/tests/integration/test_migrations.py`

**Interfaces:**
- **Consumes:** `txn_audit.record`, `assert_unlocked` and `build_lines` (Tasks 3 and 5).
- **Produces:**
  - `async ensure_opening_equity_account(db, *, household_id) -> Account`:
    - Finds code `3100`, or a `system_locked` equity account named "Opening Balance".
    - Otherwise creates it under `3000`, or top-level with code from `next_top_level_code("3", used)`.
    - Sets `system_locked=True`.
  - `async set_opening_balance(ctx, account: Account, amount: Decimal, *, as_of: date | None, project_id: uuid.UUID | None) -> None`:
    - Voids the account's current opening entry with reason `"opening balance changed"`, if any.
    - If `amount != 0`, creates a posted `is_opening=True` transaction on the account's normal side against the equity account.
    - Description `"Opening balance"`.
    - Date: `as_of` or the old entry's date or today. Project: `project_id`, or the old entry's project, or the oldest active project.
    - 400 `"create a project first"` if there is none.
    - The lock date applies to the old and new dates.
  - `AccountCreate` and `AccountUpdate` gain `opening_as_of: date | None` and `opening_project_id: uuid.UUID | None`.
  - `AccountRead.opening_balance` is computed as the signed amount of the current opening entry, or 0.
  - The `account.opening_balance` column stays 0 for every account from now on.

- [ ] **Step 1: Write failing API tests:**
  - `test_create_with_opening_balance_creates_entry`: create Cash child with opening balance 500 gives `current_balance == 500`, `opening_balance == 500`, and one posted `is_opening` transaction (Dr child 500 / Cr 3100 500).
  - `test_credit_normal_opening`: a liability child with opening balance 2000 gives Cr liability / Dr 3100, and `current_balance == 2000`.
  - `test_edit_opening_balance_replaces_entry`: PATCH `opening_balance=800` voids the old entry and creates a new one, so the balance is 800.
  - `test_opening_needs_project`: on an org with no projects, an opening balance of 500 gives 400 `"create a project first"`.
  - `test_opening_respects_lock`: an opening entry dated before the lock can't be changed (409).
  - `test_3100_is_system_locked`: deactivating or re-parenting 3100 gives 400.

- [ ] **Step 2: Write failing migration tests:**
  - `test_0008_converts_opening_balances`:
    - Upgrade to 0007.
    - Insert, as a superuser: a household with the seeded chart; one project; accounts with `opening_balance` 500 (asset), 2000 (liability, credit-normal) and 300 (inactive asset); one posted transaction.
    - Record each balance as `opening_balance + net`.
    - Upgrade to head.
    - Every account's balance is unchanged; the `opening_balance` column is all 0; 3 `is_opening` posted transactions exist; total debits equal total credits; 3100 is `system_locked`.
    - Downgrade to 0007, and the columns and balances are restored.
  - `test_0008_creates_project_when_missing`: a household with an opening balance and no project gets a "Personal" project, and the conversion succeeds.
  - `test_0008_as_non_superuser_owner`: the same as the first test, but run as a non-superuser owner under FORCE RLS (reuse the ownership-transfer code from the existing test; factor it into a helper `_make_non_superuser_owner(eng) -> str` in the test module).

- [ ] **Step 3: Run them.** Expected: FAIL.

- [ ] **Step 4: Implement** the service, the API wiring, the removal in `balances.py`, and migration 0008.
  - For each household: ensure the equity account, then create the entries dated `account.created_at::date` in the oldest active project (creating "Personal" if there is none).
  - Then zero the column and verify per household. On any mismatch, `raise RuntimeError("opening balance conversion changed balances for household <id>")`.
  - Lift FORCE RLS on `household`, `project`, `transaction`, `transaction_line` and `account` around the data changes, and restore it.
  - Record created transaction ids in `_ww_migration_created`. Downgrade deletes them and restores the column values from the entries.

- [ ] **Step 5: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 6: Commit** `feat(ledger): opening balances as entries against 3100 Opening Balance (0008)`

---

### Task 7: Account ledger with CSV export

**Files:**
- Create: `backend/app/services/ledger_view.py`, `backend/app/schemas/ledger.py`
- Modify: `backend/app/api/v1/accounts.py`
- Test: `backend/tests/integration/test_account_ledger.py`

**Interfaces:**
- **Consumes:** `BalanceView` and `rollup` (Task 4).
- **Produces:**
  - `GET /accounts/{id}/ledger`, with parameters:
    - `date_from`, `date_to`;
    - `project_id` (repeatable);
    - `include_children` (default true);
    - `limit` (default 50, max 500), `offset`;
    - `format=csv`.
  - `LedgerResponse` contains:
    - `account: AccountRead`;
    - `opening_balance: Decimal` and `closing_balance: Decimal`;
    - `total_debit: Decimal` and `total_credit: Decimal`;
    - `total_entries: int`;
    - `entries: list[LedgerEntry]`.
  - Each `LedgerEntry` has:
    - `transaction_id`, `date`, `project_id`;
    - `description`, `payee_name`, `reference_no`;
    - `account_id` and `account_name` (the line's own account, for descendants);
    - `other_accounts: str`, which is the joined names of the other accounts or `"Split"` when there are more than 2;
    - `debit: Decimal`, `credit: Decimal`, `balance: Decimal`;
    - `is_reversal: bool`, `is_replacement: bool`, `is_opening: bool`, `restricted: bool`.
  - CSV columns: `Date,Project,Description,Payee,Reference,Account,Other accounts,Debit,Credit,Balance`.

- [ ] **Step 1: Write failing tests:**
  - `test_ledger_running_balance_matches_chart`: with an opening entry and 3 posted entries, `closing_balance` equals the chart's `current_balance`, and the last entry's `balance` equals `closing_balance`.
  - `test_ledger_date_range_opening`: with `date_from` set after the first entry, `opening_balance` equals the balance as of the day before.
  - `test_ledger_excludes_void`: a voided entry is absent.
  - `test_ledger_heading_includes_children`: 5000's ledger includes the 5300 and 5400 lines with their own `account_name`, and the totals include both.
  - `test_ledger_restricted_member_no_shadow_leak`:
    - An editor without shadow access gets entries with `restricted: true` and primary amounts.
    - For them, `opening_balance + total_debit - total_credit == closing_balance`, for a debit-normal account.
    - The full `amount` appears nowhere in the response text.
  - `test_ledger_paging_keeps_running_balance`: with 120 entries, page 2 (offset 50) starts with a balance equal to page 1's last balance plus the first entry's movement.
  - `test_ledger_csv`: `format=csv` returns `text/csv` with the header row above, and a row count equal to `total_entries`.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - One SQL query over posted, non-deleted lines for the account set: the account itself, plus descendants when `include_children` is true.
  - Visible amount via the same `case` as Task 4, signed by the account's normal balance.
  - Running balance with `sum(...) over (order by date, created_at, id)` plus the opening balance.
  - `other_accounts` from an aggregated subquery.
  - CSV via `csv.writer` into a `StreamingResponse`.

- [ ] **Step 4: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 5: Commit** `feat(ledger): account ledger with running balance and CSV export`

---

### Task 8: Transaction search, paging, detail fields and templates

**Files:**
- Create: `backend/app/api/v1/templates.py`, `backend/app/schemas/template.py`
- Modify:
  - `backend/app/api/v1/transactions.py` (list filters)
  - `backend/app/api/v1/router.py` (include templates)
- Test: `backend/tests/integration/test_txn_search_templates.py`

**Interfaces:**
- **Produces:**
  - `GET /transactions` gains these parameters:
    - `q` (matches description, notes, reference and payee name, case-insensitive);
    - `date_from`, `date_to`;
    - `account_id` (descendants included);
    - `status`;
    - `amount_min`, `amount_max` (on the visible line amount);
    - `limit`, `offset`.
  - It sets the response header `X-Total-Count` and keeps the response shape. Without `limit` it returns all.
  - Templates:
    - `GET /templates`, `POST /templates`, `PATCH /templates/{id}`, `DELETE /templates/{id}`.
    - `TemplateIn` has `name`, `project_id?`, `description?`, `payee_id?` and `lines: list[{account_id, direction, amount?: Decimal, memo?}]`.
    - Permission is `transaction.create`.
    - Lines can't reference heading accounts (400) and never carry shadow fields.

- [ ] **Step 1: Write failing tests:**
  - `test_search_and_filters`: 3 transactions. `q="maid"` matches one. `account_id` set to the 5000 heading matches children's entries. `status=void` returns only voids.
  - `test_paging_header`: `limit=2` returns 2 items with `X-Total-Count: 3`. Without `limit`, all 3.
  - `test_templates_crud_and_heading_guard`: create a template, then list, patch and delete it. A template with a heading line gives 400.
  - `test_amount_filter_uses_visible_amount`: for a restricted editor, `amount_min` above the primary but below the full amount excludes the entry.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement** the filters on the existing query, plus the templates router.

- [ ] **Step 4: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 5: Commit** `feat(transactions): search, filters, paging header, templates`

---

### Task 9: Receipt attachments

**Files:**
- Create: `backend/app/services/attachments.py`
- Modify:
  - `backend/app/core/config.py` (`attachment_dir: str = "/opt/worthwise/data/attachments"`, `attachment_max_bytes: int = 10 * 1024 * 1024`)
  - `backend/app/api/v1/transactions.py`
- Test: `backend/tests/integration/test_attachments.py`

**Interfaces:**
- **Produces:**
  - `POST /transactions/{id}/attachment`: multipart field `file`. It accepts `image/jpeg`, `image/png` and `application/pdf`, checked by magic bytes, not just the header. More than 10 MB gives 413. A non-void transaction can have its attachment replaced. Needs `transaction.create` plus project write.
  - `GET /transactions/{id}/attachment`: streams the file with the stored content type and `Content-Disposition: inline; filename="<sanitised name>"`. Uses project read access. 404 if there is no attachment or no access.
  - `DELETE /transactions/{id}/attachment`: unlinks it, but keeps the file (spec 9.8).
  - The storage key is `<household_id>/<uuid4 hex><ext>` under `settings.attachment_dir`, stored in `attachment_url`.
  - `copy_attachment_fields(src: Transaction, dst: Transaction) -> None`. This task also adds the call to it inside Task 5's Correct endpoint, in `backend/app/api/v1/transactions.py` or `txn_lifecycle.py`.

- [ ] **Step 1: Write failing tests** (monkeypatch `settings.attachment_dir` to `tmp_path`):
  - `test_upload_and_download_pdf`: upload a minimal PDF (bytes starting `%PDF-`) gives 200. GET returns the same bytes with `application/pdf`.
  - `test_rejects_wrong_type_and_size`: a `.exe` disguised as `image/png` gives 415. 10 MB + 1 byte gives 413.
  - `test_cross_household_and_project_404`: another org's owner gets 404. A member without access to the project gets 404.
  - `test_filename_traversal_is_harmless`: a filename of `../../evil.pdf` is stored under the household directory, and the stored key contains no `..`.
  - `test_correct_keeps_attachment`: after Correct, the new transaction has `has_attachment` true and GET returns the same bytes.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - Write to a temp file, then `os.replace`.
  - Create the directory with mode 0o700.
  - Never use the client's filename in the path.

- [ ] **Step 4: Run the tests.** Expected: PASS, with the full suite green.

- [ ] **Step 5: Commit** `feat(transactions): receipt attachments with private storage`

---

### Task 10: Frontend: chart of accounts, account picker and ledger

**Files:**
- Create:
  - `frontend/src/components/AccountPicker.tsx`
  - `frontend/src/components/Ledger.tsx`
  - `frontend/src/lib/accounts.ts`
  - `frontend/src/lib/__tests__/accounts.test.ts`
- Modify:
  - `frontend/src/components/Accounts.tsx`
  - `frontend/src/lib/api.ts`
  - `frontend/src/index.css` (print styles)

**Interfaces:**
- **Consumes:** the endpoints from Tasks 2, 3, 4, 6 and 7.
- **Produces:**
  - `postingAccounts(accounts: Account[]) -> Account[]`: active, non-heading accounts, sorted by code.
  - `filterAccounts(accounts: Account[], query: string) -> Account[]`: matches the code prefix or a case-insensitive name substring.
  - `<AccountPicker value onChange accounts placeholder? />`: a type-ahead over `postingAccounts`.
  - `<Ledger accountId onClose />`.
  - API additions to `wwApi`:
    - `nextAccountCode(params)`;
    - `getLedger(id, params)` and `ledgerCsvUrl(id, params)` (the CSV is fetched with the auth header and saved as a blob);
    - `Account.is_heading`, `AccountCreatePayload.code?`, `opening_as_of?` and `opening_project_id?`.

- [ ] **Step 1: Write failing vitest tests** in `accounts.test.ts`:
  - `postingAccounts` drops headings and inactive accounts.
  - `filterAccounts(accounts, "51")` matches codes starting `51`.
  - `filterAccounts(accounts, "maid")` matches "Maid's salary".

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - In the new-account form:
    - Choosing a parent hides type and normal balance, and shows "Code: <preview> (automatic)" from `nextAccountCode`, with a "change" link revealing a code input.
    - Without a parent: type select, with the code previewed by type.
    - The opening balance gets an "as of" date and a project select, defaulting to the first project.
  - In the chart:
    - Heading rows are bold, show the rolled-up balance, and carry a "heading" hint.
    - Clicking a row's name opens `<Ledger>`, and the pencil icon opens the existing edit form.
  - Ledger:
    - Header with account and date range, opening balance row, entries table, totals and closing balance.
    - Paging by 50.
    - "Export CSV" and "Print" buttons. Print uses `window.print()` with a `@media print` stylesheet that hides navigation.
    - Restricted entries show a small "primary view" tag.
    - Clicking an entry calls an `onOpenTransaction(id)` prop (wired in Task 11).

- [ ] **Step 4: Run** `npx vitest run && npm run build`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(ui): automatic codes, heading accounts, account picker and ledger view`

---

### Task 11: Frontend: transactions list, detail, corrections, entry form, lock banner

**Files:**
- Create:
  - `frontend/src/components/TransactionDetail.tsx`
  - `frontend/src/components/TransactionForm.tsx` (extracted from `Transactions.tsx`)
  - `frontend/src/lib/txnForm.ts`
  - `frontend/src/lib/__tests__/txnForm.test.ts`
- Modify:
  - `frontend/src/components/Transactions.tsx`
  - `frontend/src/components/Projects.tsx` (owner lock-date section)
  - `frontend/src/lib/api.ts`

**Interfaces:**
- **Consumes:** the endpoints from Tasks 3, 5, 8 and 9, and `AccountPicker` (Task 10).
- **Produces:**
  - `formFromTransaction(t: Transaction, mode: 'correct' | 'duplicate') -> FormState`. Duplicate sets today's date. Correct keeps the date. Both copy lines, payee, reference and notes.
  - `formFromTemplate(t: Template) -> FormState`.
  - `reversePreview(t: Transaction) -> {account_id, direction}[]`, with directions swapped.
  - `canAct(t: Transaction, perms: string[]) -> {edit, void, correct, reverse}`:
    - edit only for drafts;
    - void, correct and reverse only for posted entries (void also for drafts);
    - none for void entries;
    - all require `transaction.create`;
    - void, correct and edit are false when any line is `restricted` and has a hidden part. The server stays authoritative.

- [ ] **Step 1: Write failing vitest tests** for:
  - `formFromTransaction` in both modes;
  - `reversePreview` swaps directions;
  - `canAct` for draft, posted, void and restricted entries, and without `transaction.create`.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - `TransactionForm`:
    - The existing fields, plus payee (pick or create), reference, notes and an attachment input.
    - `AccountPicker` for lines.
    - A template menu and "Save as template".
    - Ctrl+Enter saves.
    - A `mode` prop for new, edit-draft or correct.
  - The list:
    - Filters bar: search, date range, account (`AccountPicker` including headings), status and project.
    - Paging by 50 using `X-Total-Count`.
    - Void entries struck through with the reason.
  - `TransactionDetail` (a side panel):
    - All lines, links to original, replacement and reversal, the attachment link and the history.
    - Action buttons per `canAct`:
      - Void asks for a reason.
      - Correct opens the form in correct mode.
      - Reverse asks for a date, default today.
      - Duplicate opens the form.
  - The banner "Books locked up to <date>" when a lock date is set.
  - Projects tab: an "Organization" section with the lock date, editable by owners only (`orgRole === 'owner'` from the session store), read-only for others.
  - Wire the ledger's `onOpenTransaction`.

- [ ] **Step 4: Run** `npx vitest run && npm run build`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(ui): transaction search, detail, void/correct/reverse, templates, attachments, lock banner`

---

### Task 12: Rollout runbook addendum

**Files:**
- Create: `docs/superpowers/plans/2026-10-18-worthwise-phase1-rollout.md`

- [ ] **Step 1: Write the runbook**, following the style of `2026-10-17-authyantra-central-iam-rollout.md`. Steps:
  1. Pre-flight backups and a DB dump.
  2. Record the before-balances with a SQL query per account: `opening_balance + net posted`.
  3. `mkdir -p /opt/worthwise/data/attachments && chmod 700`, owned by `worker`. Add `WW_ATTACHMENT_DIR` to `.env`.
  4. Stop `worthwise-api`.
  5. Deploy the code.
  6. `alembic upgrade head` (0007, 0008) as the schema owner.
  7. Compare the after-balances with the step 2 numbers. Stop and roll back on any difference.
  8. Start the service.
  9. Ship the SPA, making files 644 and directories 755. Never run the deploy under `umask 077`.
  10. Smoke checks, one per spec acceptance item.
  11. Rollback: downgrade to 0006 or restore the dump.
  - Placeholders only; no secrets.

- [ ] **Step 2: Commit** `docs: phase-1 ledger rollout runbook`

Production execution needs the user's explicit go-ahead.
