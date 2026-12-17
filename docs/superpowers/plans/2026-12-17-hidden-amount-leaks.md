# Close Two Hidden-Amount Leaks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop a restricted member from learning a hidden amount (or an entry in a project they can't access) by posting someone else's split draft or through the import duplicate check.

**Architecture:** `post_transaction` gains the same `assert_can_touch_amounts` guard the other actions already use. `_mark_duplicates` builds its candidate set through the importer's `BalanceView`: it applies `view_conditions(view)` for project access, and adds a decrypted hidden part only for lines where `full_lines(view)` holds.

**Tech Stack:** FastAPI, async SQLAlchemy 2, Postgres RLS, pytest integration tests.

**Spec:** `docs/superpowers/specs/2026-12-17-hidden-amount-leaks-design.md`

## Global Constraints

- Owners and other full-view members see no change in posting or in duplicate flags.
- The 403 detail is exactly `locked entries`, from `assert_can_touch_amounts` in `app/services/txn_lifecycle.py`. It carries no figures.
- A refused post leaves the draft a draft.
- The duplicate check covers both match kinds, bank reference and (date, side, amount), and both obey the view.
- Errors at create and correct are unchanged.

## Review Focus

1. **The restricted member has no entry rights on the draft's project.** Expected: today's entry-rights error, not the new 403. The order is `require_entry_rights` first, then `assert_can_touch_amounts`. Test in Task 1.
2. **A split draft that balances.** Expected: still 403 for a restricted member, so the check doesn't depend on the balance error. Test in Task 1.
3. **A mixed importer** (full in project A, visible-only in B). Expected: A's split entries match on the full amount and B's on the visible amount. Test in Task 2.
4. **Same-day identical rows in one file.** Expected: the one-for-one matching is unchanged. This is covered by the existing `test_import_statements.py`, which must stay green.
5. **An importer whose view has no full projects.** Expected: no decrypt happens at all (`sees_no_hidden(view)` short-circuits). Asserted indirectly by Task 2's restricted test passing on an organisation whose key is attached.

---

### Task 1: Posting a draft with hidden amounts needs the right to see them

**Files:**
- Modify: `backend/app/api/v1/transactions.py` (`post_transaction`, ~line 394)
- Test: `backend/tests/integration/test_hidden_at_rest_figures.py`. Reuse `_world` and its `rm` (admin, no view_shadow) and `own` callers, and add a draft helper.

**Interfaces:**
- Consumes: `assert_can_touch_amounts(ctx, txn)` from `app/services/txn_lifecycle.py` (already imported in transactions.py).

- [ ] **Step 1: Write the failing tests**
  - `test_restricted_member_cannot_post_a_split_draft`:
    - The owner creates two drafts (`status: "draft"`) in project A:
      - balanced: bank debit 100 split primary 70, income credit 100 split primary 70;
      - unbalanced: bank debit 100 split primary 70, income credit 90.
    - For each, `rm` POSTs `/transactions/{id}/post`. The response is 403 with detail `"locked entries"`, and the detail contains none of `"100"`, `"90"`, `"30"`.
    - GET as the owner shows `status == "draft"`.
  - `test_owner_still_posts_a_split_draft`: the owner posts the balanced draft and gets 200 with `status == "posted"`.
  - `test_restricted_member_posts_a_plain_draft`: the owner creates an unsplit balanced draft (expense debit 10, bank credit 10), and `rm` posts it with 200.
  - `test_no_entry_rights_keeps_todays_error` (Review Focus 1): a member with `transaction.create` but only `viewer` access on A (set via `PATCH /members/{sub}/access`, as `_world` does for `mx`) posts the split draft. Assert the status code and detail equal what `require_entry_rights` returns today. Capture it with the same call on an unsplit draft, so the test doesn't hard-code the text.

- [ ] **Step 2: Run them.** Run `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/ww_test2 uv run pytest tests/integration/test_hidden_at_rest_figures.py -q -k "post"`. Expected: the restricted-split test FAILS (it gets 422 with totals for the unbalanced draft, and 200 for the balanced one).

- [ ] **Step 3: Add the guard.** In `post_transaction`, call `assert_can_touch_amounts(ctx, txn)` right after `await ctx.require_entry_rights(...)` and before the void check and `assert_balanced_or_422`.

- [ ] **Step 4: Run them again.** Same command. Expected: PASS. Then run `uv run pytest tests/integration/test_txn_lifecycle.py tests/integration/test_member_access.py -q`. Expected: PASS.

- [ ] **Step 5: Commit.** `git commit -m "fix(entries): posting a draft needs the right to see its hidden amounts"`

---

### Task 2: The import duplicate check sees only what the importer sees

**Files:**
- Modify: `backend/app/api/v1/imports.py` (`_mark_duplicates`, ~line 82). Update its docstring.
- Test: `backend/tests/integration/test_hidden_at_rest_figures.py`

**Interfaces:**
- Consumes:
  - `await ctx.balance_view() -> BalanceView`;
  - `view_conditions(view) -> list` from `app/services/balances.py`;
  - `full_lines(view)` and `sees_no_hidden(view)` from `app/services/hidden_amounts.py`.
- The candidate query joins `Transaction` and adds `*view_conditions(view)`. It also selects `full_lines(view).label("full")` (or a `case`) so each row knows whether to add its hidden part. A row adds `open_hidden(...)` only when `full` is true and `hidden_enc` is not null.

- [ ] **Step 1: Write the failing tests.** Reuse `_world` (e1 in A, full 100 / visible 70, on 2026-03-01; e3 in B, full 200 / visible 150, on 2026-03-03). Add a helper `_preview(client, headers, project, csv, reference=False)` that posts to `/transactions/import/preview` with the source account `bank`. It passes `reference_column="Ref"` when `reference=True`.
  - `test_import_duplicates_restricted_compares_visible`: `rm` previews `2026-03-01,Sale,100` and `2026-03-01,Other,70` into A. The duplicate flags are `[False, True]`.
  - `test_import_duplicates_mixed_follows_project` (Review Focus 3): first give `mx` editor access on A and B (A full, B visible-only) so they can import. Then:
    - previewing into A, `2026-03-01,x,100` is flagged;
    - previewing into B, `2026-03-03,y,200` is not flagged and `2026-03-03,z,150` is.
  - `test_import_duplicates_ignore_projects_out_of_reach`:
    - The owner creates entry E6 in project B with `reference_no: "BANK-REF-9"` on bank, plain amount 42 on 2026-03-06.
    - A member `pa`, with `transaction.create`, editor access on A only and none on B, previews into A a row `2026-03-06,q,42,BANK-REF-9` with the reference column. It is not flagged.
    - The owner previewing the same file is flagged.
  - The existing `test_import_duplicate_check_uses_full_amount` (owner, `[True, False]`) must stay as it is.

- [ ] **Step 2: Run them.** Run `... uv run pytest tests/integration/test_hidden_at_rest_figures.py -q -k "import"`. Expected: the restricted, mixed and out-of-reach tests FAIL.

- [ ] **Step 3: Change `_mark_duplicates`** as described in the Interfaces block. The full-amount decrypt runs only for rows the view sees in full. When `sees_no_hidden(view)` holds, `session_key` is never called.

- [ ] **Step 4: Run them again.** Same command. Expected: PASS. Then run `uv run pytest tests/integration/test_import_statements.py -q`. Expected: PASS (Review Focus 4).

- [ ] **Step 5: Run the full suites.** Run `uv run pytest tests -q --ignore=tests/integration` and the full integration suite (`... uv run --with "psycopg[binary]" pytest tests/integration -q`). Expected: all PASS. Run `uv run ruff check` on the touched files: clean.

- [ ] **Step 6: Commit.** `git commit -m "fix(import): duplicate check compares only what the importer can see"`
