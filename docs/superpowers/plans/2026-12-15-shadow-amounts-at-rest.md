# Shadow Amounts Encrypted at Rest Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store each transaction line's hidden (shadow) part encrypted with the organisation's data key, so a database dump or stolen backup can't reveal it, while every figure every user sees stays exactly the same.

**Architecture:** `transaction_line` loses `amount` and `shadow_amount` and gains `hidden_enc` (`enc1:` + AES-GCM blob bound to `line:{household_id}:{line_id}`). Each request unwraps the organisation's data key once into the DB session's `info`. ORM lines then decrypt themselves lazily through read-only `shadow_amount` / `amount` properties. SQL aggregates sum `primary_amount` and add decrypted hidden parts per group through one helper module, `app/services/hidden_amounts.py`.

**Tech Stack:** FastAPI, async SQLAlchemy 2, Alembic, Postgres (RLS, roles `ww_app` / `ww_system`), `cryptography` AES-GCM, React + vitest.

**Spec:** `docs/superpowers/specs/2026-12-15-shadow-amounts-at-rest-design.md`

## Global Constraints

- Stored value: `hidden_enc = "enc1:" + encrypt_field(dek, f"{hidden:.4f}"-style 4-decimal string, aad=f"line:{household_id}:{line_id}")`. Reuse `encrypt_field` / `decrypt_field` from `app/core/crypto.py`.
- `hidden_enc IS NULL` means no hidden part (full = `primary_amount`). A stored hidden value is always > 0. A split with zero hidden part keeps its `split_mode` and has `hidden_enc = NULL`.
- Check constraints after migration: `amounts_non_negative` = `primary_amount >= 0`; `hidden_only_when_split` = `split_mode <> 'none' OR hidden_enc IS NULL`.
- Blobs are never copied between lines. Every new line id gets a fresh encryption.
- No hidden figure may appear in an exception message, log line, HTTP error detail or audit row. Error texts name the line id at most.
- People not allowed to see hidden amounts get exactly today's responses; people allowed see exactly today's figures.
- Migration revision `0027_hidden_amounts_at_rest`, `down_revision = "0026_lending_stopped_email"`. It must raise before any change when `WW_MASTER_KEY` is unset.
- Backup file format string stays `"worthwise-backup-2"`. Ruling: the file's line fields (`amount`, `primary_amount`, `shadow_amount`, all in clear) are unchanged, so no version bump is needed. Restore keeps accepting every existing file.
- One-sided split note copy (exact): "Only one side of this entry is split. Anyone who sees the other side can work out the hidden part. Split both sides to keep it hidden."
- Nothing is pushed, merged to main or deployed without the owner asking. The deploy waits until the owner confirms the master key is saved off the server.

## Review Focus

1. **A session without the key reads a split line** (a timer job, a script, a test session). Expected: `HiddenAmountError` is raised, never a silent fallback to the visible part. Test owned by Task 2.
2. **A split that hides nothing** (100% visible, or absolute primary = amount). Expected: it saves, reverses, corrects and imports as today, with `split_mode` kept and `hidden_enc` NULL. Test owned by Task 3.
3. **A caller with full amounts in one project and visible-only in another.** Expected: hidden parts are added only for the first project, in balances, reports, ledger and search. Test owned by Task 4.
4. **Ledger page 2 after a page 1 with split lines.** Expected: the running balance on page 2 continues page 1 exactly. Test owned by Task 4.
5. **A restricted member searches by an entry's full amount.** Expected: no match, just as today. Test owned by Task 4.

---

### Task 1: Figures snapshot script (runs on old and new code)

Committed before any storage change, so the same script can snapshot the rehearsal database on the old code and again after the migration.

**Files:**
- Create: `backend/scripts/figures_snapshot.py`
- Test: `backend/tests/integration/test_figures_snapshot.py`

**Interfaces:**
- Produces: `async def snapshot(session_factory, household_ids: list[uuid.UUID] | None = None) -> dict`, plus a CLI `python -m scripts.figures_snapshot OUT.json [--time]`.

- [ ] **Step 1: Write the failing test** `test_snapshot_is_deterministic_and_covers_both_views`:
  - Seed one organisation through the API (helpers in `tests/integration/helpers.py`) with one entry split 70/30 on both sides and one plain entry.
  - Call `snapshot()` twice.
  - Assert equal results.
  - Assert `result[str(hid)]["full"]["balances"]` holds the full figure (100) and `["visible"]["balances"]` the primary figure (70) on the bank account.

- [ ] **Step 2: Run it.** Run `uv run pytest tests/integration/test_figures_snapshot.py -q`. Expected: FAIL, module not found.

- [ ] **Step 3: Implement the snapshot.** For each household, under `set_rls_context(household, owner)`:
  - If `app.services.hidden_amounts.attach_key` is importable, call it. Use `try/except ImportError`: it doesn't exist yet in this task.
  - Compute two views: `None` ("full") and `BalanceView(project_ids=None, full_amount_project_ids=frozenset())` ("visible").
  - For each view, record:
    - `compute_account_balances` for all accounts;
    - `compute_opening_amounts`;
    - `ledger_rows` over all projects, as sorted tuples;
    - `account_ledger` (no limit) for each account with lines, keeping every entry's debit, credit and balance plus the totals.
  - Write every Decimal as `str()`. Sort all keys.
  - `--time` prints each section's elapsed seconds to stderr.

- [ ] **Step 4: Run it.** Same command. Expected: PASS.

- [ ] **Step 5: Commit.** `git commit -m "chore(scripts): figures snapshot for before/after comparison"`

---

### Task 2: The hidden-amounts module

**Files:**
- Create: `backend/app/services/hidden_amounts.py`
- Test: `backend/tests/test_hidden_amounts.py` (unit, no DB)

**Interfaces:**
- Produces, all in `app.services.hidden_amounts`:
  - `PREFIX = "enc1:"`
  - `KEY_INFO = "ww_line_key"`, the key under which the session `info` dict stores the line key.
  - `class HiddenAmountError(RuntimeError)`.
  - `@dataclass(frozen=True) class LineKey: household_id: uuid.UUID; dek: bytes`.
  - `def line_aad(household_id, line_id) -> str` returns `f"line:{household_id}:{line_id}"`.
  - `def seal(key: LineKey, line_id: uuid.UUID, hidden: Decimal) -> str | None`. Returns None when hidden == 0. Raises `ValueError` when < 0. Quantizes to `0.0001`.
  - `def open_hidden(key: LineKey, line_id: uuid.UUID, stored: str | None) -> Decimal`. Returns `Decimal("0.0000")` for None. Raises `HiddenAmountError` on a bad prefix or a failed decrypt; the message names only the line id.
  - `async def attach_key(db: AsyncSession, household_id: uuid.UUID) -> None` unwraps `Household.wrapped_dek` into `db.info[KEY_INFO]`. If `wrapped_dek` is NULL it stores nothing, so a later read fails loudly.
  - `def session_key(session) -> LineKey` accepts an `AsyncSession` or a sync `Session`. Raises `HiddenAmountError("no line key on this session")`.
  - `def full_lines(view: BalanceView | None)` is the SQL condition "caller sees this line's full amount":
    - `true()` when `view is None` or `view.full_amount_project_ids is None`;
    - `false()` when that set is empty;
    - otherwise `Transaction.project_id.in_(...)`.
  - `async def hidden_sums(db, keyed: Select, *, view) -> dict[tuple, Decimal]` (used in Task 4).
  - `async def hidden_for_lines(db, line_ids, *, view) -> dict[uuid.UUID, Decimal]` (used in Task 4).

- [ ] **Step 1: Write failing unit tests:**
  - `test_round_trip`: `open_hidden(k, lid, seal(k, lid, D("30000"))) == D("30000.0000")`, and the sealed value starts with `"enc1:"`.
  - `test_zero_hidden_is_none`: `seal(k, lid, D("0")) is None` and `open_hidden(k, lid, None) == D("0.0000")`.
  - `test_blob_moved_to_other_line_fails`: opening with another line id raises `HiddenAmountError`.
  - `test_blob_moved_to_other_org_fails`: same blob, a `LineKey` with the same dek but another household id, raises `HiddenAmountError`.
  - `test_error_never_carries_the_amount`: after a failed open of a sealed `D("12345.6789")`, `"12345" not in str(exc)`.
  - `test_session_without_key_raises`: `session_key(Session())` raises `HiddenAmountError`.

- [ ] **Step 2: Run them.** Run `uv run pytest tests/test_hidden_amounts.py -q`. Expected: FAIL, import error.

- [ ] **Step 3: Implement the pure functions plus `attach_key`, `session_key` and `full_lines`.** `hidden_sums` and `hidden_for_lines` come in Task 4; leave them out here.

- [ ] **Step 4: Run them.** Same command. Expected: PASS.

- [ ] **Step 5: Commit.** `git commit -m "feat(crypto): seal and open a line's hidden part"`

---

### Task 3: Storage switch: migration, model, write path, backup

After this task the per-line paths work, and so do these suites: migrations, txn lifecycle, backup/restore and unit tests. The SQL aggregate sites still reference the dropped column until Task 4, so the **full suite goes green only at the end of Task 4**.

**Files:**
- Create: `backend/migrations/versions/0027_hidden_amounts_at_rest.py`
- Modify:
  - `backend/app/models/transaction.py`: columns, constraints, properties, module docstring.
  - `backend/app/api/deps.py:318`: call `attach_key(session, household_id)` right after the household's `set_rls_context`. It covers both the nominee branch and the member branch.
  - `backend/app/services/txn_lifecycle.py`: `has_hidden_amounts`, `build_lines`, `mirror_lines`.
  - `backend/app/api/v1/transactions.py`, at lines 180, 345, 453 and 525: pass the key.
  - `backend/app/services/opening.py:326`: pass the key.
  - `backend/app/api/v1/imports.py:312-330`: construct lines without `amount` / `shadow_amount`.
  - `backend/app/services/backup.py`: dump and restore of `transaction_line`.
  - Tests that build lines directly: `tests/integration/test_budgets.py`, `tests/integration/test_end_to_end.py`, and `tests/integration/test_migrations.py` (`_ledger_balances` reads `l.amount` at head; use `primary_amount`).
- Test:
  - `backend/tests/integration/test_hidden_at_rest_storage.py`
  - extend `tests/integration/test_migrations.py`
  - extend `tests/integration/test_backup_restore.py`

**Interfaces:**
- Consumes: Task 2's `LineKey`, `seal`, `open_hidden`, `attach_key`, `session_key`.
- Produces:
  - `TransactionLine.hidden_enc: Mapped[str | None]` (Text).
  - Read-only properties `TransactionLine.shadow_amount -> Decimal` and `TransactionLine.amount -> Decimal` (= primary + shadow).
    - `shadow_amount` returns `Decimal("0.0000")` when `hidden_enc` is None.
    - Otherwise it decrypts via `session_key(object_session(self))` and caches the result in the instance `__dict__`.
    - Neither property is a mapped attribute. Use plain un-annotated properties so SQLAlchemy doesn't try to map them.
  - `build_lines(payload_lines, key: LineKey) -> list[TransactionLine]`.
    - Sets an explicit `id=uuid.uuid4()` per line, and `hidden_enc = seal(key, id, split.shadow_amount)`.
    - Pre-fills the cache with the plain hidden value so the new lines need no decrypt.
    - Checks `primary + hidden == amount`, and raises 422 otherwise.
  - `mirror_lines(txn, key: LineKey) -> list[TransactionLine]` re-seals each original's `shadow_amount` under the new line id.
  - `has_hidden_amounts(txn)` becomes `any(ln.hidden_enc is not None for ln in txn.lines)`.

- [ ] **Step 1: Write failing tests** in `test_hidden_at_rest_storage.py`, through the API as the owner:
  - `test_split_entry_round_trips`: post a 70/30 percent split on both sides. GET returns `amount == 100`, `shadow_amount == 30`, `primary_amount == 70`. The raw row (`text("SELECT * FROM transaction_line")`) has a `hidden_enc` starting `enc1:` and no `amount` / `shadow_amount` columns.
  - `test_reverse_and_correct_reseal_per_line`: reverse and correct the split entry. The new lines' `hidden_enc` differ from the originals, and the API shows the same 30 hidden.
  - `test_zero_hidden_split_keeps_mode` (Review Focus 2): post `split_mode=percent, split_percent=100`. The line has `split_mode == "percent"` and `hidden_enc IS NULL`, and reverse, correct and import of such a line succeed.
  - `test_no_plain_hidden_value_in_any_table`: seed hidden 12345.6789. For every table in `public`, `SELECT count(*) FROM "<t>" x WHERE x::text LIKE '%12345.6789%'` is 0.
  - `test_reading_without_key_raises` (Review Focus 1): open a plain session, set the RLS context and load the line without `attach_key`. Reading `.amount` raises `HiddenAmountError`.

- [ ] **Step 2: Add migration tests** in `test_migrations.py`:
  - `test_0027_encrypts_and_downgrades`: at `0026_lending_stopped_email`, insert a split line (amount 100, primary 70, shadow 30) and a plain line. Upgrade to head: `hidden_enc` decrypts to `30.0000`, the plain line is NULL, `amount` and `shadow_amount` are gone. Downgrade to 0026: the columns and values are back exactly. Upgrade again: it works.
  - `test_0027_gives_every_org_a_key`: a household with `wrapped_dek` NULL gets one after the upgrade.
  - `test_0027_refuses_without_master_key`: monkeypatch `settings.master_key = ""`. The upgrade raises, and the version stays `0026_lending_stopped_email`.

- [ ] **Step 3: Add backup tests** in `test_backup_restore.py`:
  - `test_split_lines_survive_backup_and_restore`: the backup file's line carries `"shadow_amount": "30.0000"` and `"amount": "100.0000"`, and no `hidden_enc`. After restore into a fresh org, the entry reads back 100/70/30.
  - `test_restore_old_file_with_split_lines`: a hand-built `worthwise-backup-2` dict with `amount`, `primary_amount` and `shadow_amount` restores the same way.
  - `test_restore_refuses_lines_that_dont_add_up`: amount ≠ primary + shadow gives `RestoreError`, and the message has no figures.

- [ ] **Step 4: Run them.** Run `uv run pytest tests/integration/test_hidden_at_rest_storage.py tests/integration/test_migrations.py tests/integration/test_backup_restore.py -q`. Expected: FAIL.

- [ ] **Step 5: Write migration 0027.** Follow `0008_opening_entries.py` for row security: `_lift_force` / `_restore_force` on `household`, `transaction` and `transaction_line`. Upgrade, in this order:
  1. Check the master key.
  2. Add `hidden_enc`.
  3. Give each household with NULL `wrapped_dek` a `wrap_dek(generate_dek())`.
  4. For each line with `shadow_amount > 0`, joined to its transaction's `household_id`, write `seal(...)`.
  5. Re-read every converted line and compare `open_hidden == shadow_amount`. Raise on any mismatch; the message has the line id only.
  6. Drop `split_sums_to_amount` and `amounts_non_negative`, then drop `amount` and `shadow_amount`.
  7. Add the two new constraints.
  
  Downgrade reverses it: add the columns nullable, fill them from the decrypt, set NOT NULL, restore the old constraints, drop the new ones and `hidden_enc`. Generated keys stay.

- [ ] **Step 6: Change the model and the write path** per the Interfaces block. Then update the callers:
  - In `transactions.py` and `opening.py`, pass `session_key(ctx.db)`.
  - Imports build unsplit lines with `primary_amount` only.
  - Update the model docstring to describe `hidden_enc`.

- [ ] **Step 7: Change backup.**
  - `dump`: for `transaction_line` rows, remove `hidden_enc` and add `amount` and `shadow_amount` as strings, decrypting with `session_key(ctx.db)`.
  - `restore`: for `transaction_line`, read `shadow_amount` (default 0) and, if present, `amount`. Check `primary + shadow == amount`, and raise `RestoreError("a transaction line's amounts don't add up")` otherwise. Set `hidden_enc = seal(key, new_id, shadow)`.
  - Update the module docstring.

- [ ] **Step 8: Fix the tests that build lines directly** (budgets, end_to_end, test_migrations `_ledger_balances`) to use `primary_amount` only or `build_lines(..., key)` after `attach_key`.

- [ ] **Step 9: Run them.** Run the Step 4 command plus `uv run pytest tests -q --ignore=tests/integration` and `uv run pytest tests/integration/test_txn_lifecycle.py tests/integration/test_end_to_end.py tests/integration/test_import_statements.py tests/integration/test_opening_entries.py -q`. Expected: PASS.

- [ ] **Step 10: Commit.** `git commit -m "feat(ledger): hidden part of a line encrypted at rest"`

---

### Task 4: Aggregates and searches through the helper

**Files:**
- Modify:
  - `backend/app/services/hidden_amounts.py`: add `hidden_sums` and `hidden_for_lines`.
  - `backend/app/services/balances.py`: remove `visible_amount`. The 4 queries sum `TransactionLine.primary_amount`, then add `hidden_sums`.
  - `backend/app/services/reporting/query.py`: `ledger_rows`.
  - `backend/app/services/ledger_view.py`: opening, totals, per-row amounts, running balance.
  - `backend/app/services/reporting/drilldown.py`: `entries`.
  - `backend/app/services/reconciliation.py`: `cleared_balance`.
  - `backend/app/api/v1/transactions.py:257-268`: amount-range search.
  - `backend/app/api/v1/imports.py:82-96`: duplicate check.
  - `backend/app/services/reconciliation.py`: `_signed_sql` uses `primary_amount`.
- Test: `backend/tests/integration/test_hidden_at_rest_figures.py`

**Interfaces:**
- Consumes: Task 2 and Task 3 interfaces.
- Produces:
  - `hidden_sums(db, keyed, *, view) -> dict[tuple, Decimal]`. `keyed` is a `Select` of the group-key columns only, with its joins (including `Transaction`) and where-clause.
    - The helper adds `TransactionLine.id` and `TransactionLine.hidden_enc` and filters `hidden_enc IS NOT NULL` and `full_lines(view)`.
    - It decrypts each row and sums the raw (unsigned) hidden parts per tuple of key values.
    - It returns `{}` without querying when `full_lines(view)` is `false()`.
    - Callers apply direction or sign themselves. Every key the helper returns also appears in the caller's primary-sum rows, so add into those.
  - `hidden_for_lines(db, line_ids, *, view) -> dict[uuid.UUID, Decimal]` covers only lines whose full amount the view sees.
  - `balances.visible_amount` no longer exists. A forgotten caller fails at import, never silently.

- [ ] **Step 1: Write failing integration tests.** Seed one org through the API:
  - project A with an entry split on both sides (100 = 70 + 30);
  - project A with an entry split on the debit side only (50 = 20 + 30 on the bank line, 50 plain on income);
  - project B with a split entry (200 = 150 + 50);
  - plain entries.
  
  Callers:
  - owner;
  - restricted member (no shadow anywhere);
  - mixed member (full in A, visible-only in B).
  
  Tests:
  - `test_balances_match_today_for_each_caller`: for each caller, `/accounts` balances (both currency shapes) and opening amounts equal the hand-computed full or visible figures.
  - `test_reports_match_today_for_each_caller`: income statement and balance sheet totals, and the drilldown `entries` amounts and totals, per caller.
  - `test_mixed_caller_gets_hidden_only_where_allowed` (Review Focus 3): the mixed member's bank balance = A full + B visible.
  - `test_ledger_running_balance_across_pages` (Review Focus 4): an account ledger with `limit=2`. Page 2's first balance = page 1's last balance + its own movement, and the closing balance equals the unpaged ledger's.
  - `test_reconciliation_cleared_balance_includes_hidden`: ticking the split bank line clears 100.
  - `test_amount_search_owner_matches_full`: search `amount_min=100&amount_max=100` finds the split entry for the owner.
  - `test_amount_search_restricted_never_matches_hidden` (Review Focus 5): the same search as the restricted member finds nothing, and `amount_min=70&amount_max=70` finds it.
  - `test_import_duplicate_check_uses_full_amount`: importing a bank row of 100 on that date is marked duplicate.
  - `test_csv_export_and_reconciliation_lines_show_full`: the owner's `/export/transactions.csv` has 100 on the split bank line, and the reconciliation state lists it as 100. These paths read through the lazy line properties.

- [ ] **Step 2: Run them.** Run `uv run pytest tests/integration/test_hidden_at_rest_figures.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement `hidden_sums` and `hidden_for_lines`,** then convert each site:
  - **balances** (4 functions): `keyed` is the same select of the group columns with the same joins and conditions. Add each hidden sum into `net_by_account[account][direction]` (or the `(account, currency)` key) before `_net_for_account`.
  - **`ledger_rows`**: `keyed = select(*group)` with the same joins and conditions. For each group, add `+hidden` when `on_natural` for that group (derive it from its `direction` and `Account.type`), otherwise `-hidden`.
  - **`ledger_view.account_ledger`**: the SQL keeps working on `primary_amount`. Then add hidden parts:
    - Fetch every hidden line matching `up_to` and `full_lines(view)`, with its order key `(date, created_at, transaction_id, sort_order, line_id)`, its signed sign and its debit/credit side. Decrypt them.
    - Add the hidden parts of lines before `date_from` to `opening`.
    - Add the in-range ones to `total_debit`, `total_credit` and `movement`.
    - Each page row also selects its order key and line id. Add the line's own hidden part to its debit or credit.
    - Running balance: the SQL window value + the hidden opening + the prefix sum of signed in-range hidden parts with order key ≤ the row's key. Use `bisect_right` over the sorted keys. Python `uuid.UUID` ordering matches Postgres byte order.
  - **drilldown `entries`**: also select `TransactionLine.id`, then add `hidden_for_lines(...)[line_id]` to `line_amount` before signing.
  - **`cleared_balance`**: reconciliation is gated to full-amount callers, so use `view=None`. Key on `TransactionLine.direction`, and sign with the account's own side.
  - **amount search**: SQL match on `primary_amount` for lines where `NOT full_lines(view) OR hidden_enc IS NULL`. Separately, fetch split lines in full projects (same household, `primary_amount <= amount_max` when a max is given) and decrypt them. Collect the transaction ids whose full amount is in range. The condition becomes `or_(exists(sql_match), Transaction.id.in_(ids))`.
  - **imports duplicate check**: select `TransactionLine.id, primary_amount, hidden_enc`. Today's check uses full amounts, so keep that: the amount is `primary + open_hidden(...)`.

- [ ] **Step 4: Run the whole backend suite.** Run `uv run pytest tests -q` and `uv run pytest tests/integration -q`. Expected: all PASS, including the existing visibility suites (`test_balance_visibility`, `test_member_access`, `test_nominees`, `test_account_ledger`, `test_drilldown`, `test_reconciliation`, `test_txn_search_templates`).

- [ ] **Step 5: Run lint.** Run `uv run ruff check app tests scripts migrations`. Expected: clean.

- [ ] **Step 6: Commit.** `git commit -m "feat(ledger): full totals add decrypted hidden parts"`

---

### Task 5: One-sided split note in the entry form

**Files:**
- Modify:
  - `frontend/src/lib/txnForm.ts`
  - `frontend/src/components/TransactionForm.tsx`: show the note near the totals, using the form's existing hint style.
- Test: `frontend/src/lib/__tests__/txnForm.test.ts`

**Interfaces:**
- Produces: `export function oneSidedSplit(rows: FormRow[]): boolean`.
  - A row hides something when `split_primary` is non-empty and `toUnits(split_primary) < toUnits(amount)`.
  - The function is true when hiding rows exist on exactly one direction.

- [ ] **Step 1: Write failing tests** in `describe('oneSidedSplit')`:
  - debit row 100 with split_primary 70, credit row 100 unsplit → `true`;
  - both rows split → `false`;
  - neither split → `false`;
  - debit split_primary equal to amount (hides nothing), credit unsplit → `false`;
  - two debit rows split, credit unsplit → `true`.

- [ ] **Step 2: Run them.** Run `npx vitest run src/lib/__tests__/txnForm.test.ts`. Expected: FAIL.

- [ ] **Step 3: Implement `oneSidedSplit`, and render the exact copy from Global Constraints** when it is true. The note is a warning only; saving stays enabled.

- [ ] **Step 4: Run the checks.** Run `npx vitest run` and `npx tsc --noEmit`. Expected: PASS.

- [ ] **Step 5: Commit.** `git commit -m "feat(ui): warn when only one side of an entry is split"`

---

### Task 6: Rehearsal and release (only when the owner asks to deploy)

No code. Follow the deploy recipe in the `worthwise-deploy` memory note. Every step below that touches the server or deletes something needs the owner's go at that time.

- [ ] **Step 1: Hold.** The owner confirms the master key is saved somewhere off the server. Until then, stop here.
- [ ] **Step 2: Rehearse on `ww_rehearse`, a fresh copy of live.**
  1. On the **old** code, seed a synthetic organisation into `ww_rehearse` with a few thousand split entries (both sides split, spread over a few accounts and months), so `--time` measures a split-heavy organisation and not only live's few splits. A throwaway script or SQL is enough; it is not committed, and the organisation exists only in `ww_rehearse`.
  2. Snapshot on the **old** code: `figures_snapshot.py before.json --time`.
  3. Run the migration up, then `VACUUM FULL transaction_line;` and `CHECKPOINT;`. Reason: dropped-column values and old row versions stay in the data files until the table is rewritten, and WAL older than the rewrite still holds them until it is recycled.
  4. Snapshot on the **new** code: `after.json --time`.
  5. `diff before.json after.json` must be empty.
  6. Each section's time on the new code ≤ old × 1.5 + 0.2 s.
  7. Downgrade, upgrade again (then `VACUUM FULL transaction_line;` and `CHECKPOINT;` again), snapshot, and diff again (also empty).
  8. `pg_dump ww_rehearse | grep` for a few known hidden values from `before.json`: no hits.
- [ ] **Step 3: Back up without the settings file.** Take the deploy backup (DB dump, code, web files) into a `backup-*` folder with no `.env` copy. If `.env` must change, copy it once to `/opt/worthwise/env-backups/` (root-only).
- [ ] **Step 4: Deploy and migrate, then run `VACUUM FULL transaction_line;` and `CHECKPOINT;`** (same reason as in the rehearsal: the rewrite removes dropped-column values and old row versions from the data files; `VACUUM FULL` locks the table while it runs, so do it inside the deploy window). **Then check the live figures** with the same snapshot diff against a pre-deploy snapshot.
- [ ] **Step 5: Get the owner's yes, then delete the `env.bak` / `env.before-*` copies** from the five old `backup-*` folders.
- [ ] **Step 6: After a clean week, get the owner's yes, then delete every `backup-*` dump from before this release,** the pre-migration one included.
- [ ] **Step 7: Update the `worthwise-deploy` memory note:**
  - backups never copy `.env`;
  - env backups go to `env-backups/`;
  - the master key has an off-server copy.
