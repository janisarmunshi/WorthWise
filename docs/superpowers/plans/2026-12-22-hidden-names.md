# Category, payee and rule names stay with their projects — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A member who can open only some projects no longer sees category names, payee names, rules or category budget lines that belong only to projects they can't open.

**Architecture:** Extend `app/services/account_visibility.py` (already hides banks and cards) to hide income and spending accounts too, add payee visibility next to it, and add a pure rule-visibility check in a new module. Routes for accounts, payees, rules, category budgets and statement import filter through these. One small migration adds `rule.created_by`.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, Postgres; pytest (integration tests need `WW_TEST_DATABASE_URL`); React article page (vitest).

**Spec:** `docs/superpowers/specs/2026-12-22-hidden-names-design.md`

## Global Constraints

- "Limited member" = `ctx.accessible_project_ids()` is not `None`. Everyone else is unaffected: every new function returns an empty set for them.
- An account or payee is visible to a limited member when it is used in a project they can open, or used nowhere. Uses: entry lines / entry payee, recurring entries, loans and deposits (accounts only, as today), templates (a template with no project counts as used in every project).
- Name matching against hidden payees ignores case.
- Hidden things answer exactly like missing things: same status, same message. No message ever names a hidden category, payee or rule.
- Rule 404 message stays `"rule not found"`. Category budget 404 message stays `"account not found or is not an expense/income category"`.
- Migration: `0032_rule_created_by`, down-revision `0031_todos`; `rule.created_by` UUID nullable, FK `app_user.id` ON DELETE SET NULL. Existing rules keep NULL (count as someone else's).
- No "encrypted" wording anywhere; the article only claims what the code does.

## Review Focus

1. **A category used in both an open and a closed project** stays visible (used in an open project wins). Pinned in Task 1.
2. **A helper creates a payee whose name is hidden, then uses it in Home** — gets the existing payee, and afterwards sees it in the list. Pinned in Task 2.
3. **A rule the helper made that names a hidden payee** stays visible to them; the same rule made by the owner does not. Pinned in Task 3.
4. **A `regex` rule condition that is not a valid pattern** must not crash the rules list (treat as mentioning nothing). Pinned in Task 3.
5. **Statement import by a helper** must not suggest a hidden category from a rule they can't see. Pinned in Task 3.

---

### Task 1: Categories used only in closed projects are hidden

**Files:**
- Modify: `backend/app/services/account_visibility.py`
- Modify: `backend/tests/integration/test_account_names.py` (its "spending categories stay available" line changes meaning)
- Test: `backend/tests/integration/test_hidden_names.py` (new)

**Interfaces:**
- Produces: `hidden_account_ids(ctx) -> set[uuid.UUID]` now includes income/expense/equity accounts used only in closed projects. `_uses(ctx)` also counts template lines (`TransactionTemplate.lines[*].account_id`; project `None` = every project).

- [ ] **Step 1: Write the failing tests** in `test_hidden_names.py`, reusing `world`, `member` from `tests.integration.test_currency_transfer` and `make_account`, `post_lines` from helpers. A shared helper `_spend(client, w, project, category_id, bank_id)` posts one entry.
  - `test_a_category_used_only_in_a_closed_project_is_hidden`: owner makes expense "Medical" and "Groceries"; posts Medical in Personal, Groceries in House. Helper on House: account names include "Groceries", exclude "Medical"; owner sees both.
  - `test_a_category_used_in_an_open_project_too_stays`: Medical also posted in House → helper sees it.
  - `test_an_unused_category_stays`: "Gifts" unused → helper sees it.
  - `test_a_category_in_a_template_for_every_project_stays`: a template with no project using Medical → helper sees Medical.
  - `test_a_helper_cannot_post_to_a_hidden_category`: helper posts Medical in House → 400 with the existing `assert_visible_accounts` message.
- [ ] **Step 2: Run** `pytest tests/integration/test_hidden_names.py -q` — Expected: first, fourth and fifth fail (Medical visible / post accepted).
- [ ] **Step 3: Implement** — drop the `HOLDS_MONEY` filter in `hidden_account_ids`; add template uses to `_uses` (a no-project template pairs each account with every project id of the household). Update the module docstring.
- [ ] **Step 4: Run** the new file plus `test_account_names.py`, `test_currency_transfer.py`, `test_reports*` — fix `test_account_names.py`'s category assertion to the new rule (categories used in an open project or unused stay). Then the full server suite: Expected all pass; any other failure is a test that relied on a limited member seeing a closed project's category — decide per case and ledger it.
- [ ] **Step 5: Commit** `feat(privacy): categories used only in projects you can't open are hidden`.

### Task 2: Payees used only in closed projects are hidden

**Files:**
- Modify: `backend/app/services/account_visibility.py`, `backend/app/api/v1/payees.py`
- Test: `backend/tests/integration/test_hidden_names.py`

**Interfaces:**
- Produces: `hidden_payee_ids(ctx) -> set[uuid.UUID]` and `hidden_payee_names(ctx) -> list[str]` in `account_visibility.py`. Uses: `Transaction.payee_id` (not deleted), `RecurringEntry.payee_id`, `TransactionTemplate.payee_id` (no project = every project).

- [ ] **Step 1: Failing tests**
  - `test_a_payee_used_only_in_a_closed_project_is_hidden`: entries with payee "Dr Mehta" in Personal and "Shoprite" in House; helper's `GET /payees` has Shoprite, not Dr Mehta; owner has both; an unused payee "Tailor" is listed for the helper.
  - `test_naming_a_hidden_payee_reuses_it_quietly`: helper `POST /payees {"name": "Dr Mehta"}` → 201 with the existing payee's id; after the helper posts an entry in House with that payee, `GET /payees` lists it for them.
  - `test_a_visible_duplicate_payee_still_says_it_exists`: helper `POST /payees {"name": "Shoprite"}` → 409 as today.
- [ ] **Step 2: Run** — Expected: first two fail.
- [ ] **Step 3: Implement** the two functions and filter `list_payees`; in `create_payee`, when the existing payee is in `hidden_payee_ids`, return it (201) instead of 409.
- [ ] **Step 4: Run** the file and `tests/integration -k payee` — Expected: pass.
- [ ] **Step 5: Commit** `feat(privacy): payees used only in projects you can't open are hidden`.

### Task 3: Rules show only what you can see

**Files:**
- Create: `backend/app/services/rule_visibility.py`, `backend/migrations/versions/0032_rule_created_by.py`
- Modify: `backend/app/models/rule.py`, `backend/app/api/v1/rules.py`, `backend/app/api/v1/imports.py`
- Test: `backend/tests/test_rule_visibility.py` (new, pure), `backend/tests/integration/test_hidden_names.py`

**Interfaces:**
- Produces: `mentions_hidden(conditions: list[dict], actions: list[dict], hidden_accounts: set[uuid.UUID], hidden_names: list[str]) -> bool` (pure) and `async visible_rules(ctx, rules: list[Rule]) -> list[Rule]` (rules the caller made are always kept; everyone who sees all projects gets the list back unchanged).
- Matching: account fields (`account_id`, `category_account_id`) — any value (single or list, as string uuid) in `hidden_accounts`. `payee_name` conditions, lower-cased: `is`/`is_not` equality, `one_of`/`not_one_of` any equality, `contains`/`does_not_contain` value in name or name in value, `regex` `re.search` against each name (an invalid pattern mentions nothing). `payee_name` actions: equality.

- [ ] **Step 1: Pure failing tests** in `tests/test_rule_visibility.py`: equality, contains both ways ("Mehta" vs "Dr Mehta", "dr mehta clinic" vs "Dr Mehta"), `one_of`, regex hit, invalid regex `"("` → False, hidden category id in an action → True, visible everything → False, `payee_name` action rename to a hidden name → True.
- [ ] **Step 2: Integration failing tests**:
  - `test_rules_naming_hidden_things_are_left_out`: owner rules "payee contains Mehta → Medical" and "payee is Shoprite → Groceries"; helper on House lists only the Shoprite rule; `PATCH` and `DELETE` of the Mehta rule → 404 `"rule not found"`; owner lists both.
  - `test_a_helpers_own_rule_stays_theirs`: helper creates "payee contains Mehta → Groceries" → it is in their list.
  - `test_import_ignores_rules_you_cannot_see`: helper imports a CSV into the House bank with a "Dr Mehta" line; the preview's suggested category is not Medical.
- [ ] **Step 3: Run** both — Expected: fail (module missing; rules visible).
- [ ] **Step 4: Implement** migration + model column; `create_rule` sets `created_by=ctx.user.id`; `list_rules` returns `visible_rules`; `_get_owned_rule` raises the same 404 when the rule is not visible; `_resolve_payee_and_category` runs `visible_rules` first (check its call sites pass `ctx`). `RuleRead` unchanged.
- [ ] **Step 5: Run** the two files, `tests/integration -k "rule or import"`, `test_migrations` — Expected: pass.
- [ ] **Step 6: Commit** `feat(privacy): rules that mention hidden names are left out`.

### Task 4: Category budget lines follow their category

**Files:**
- Modify: `backend/app/api/v1/category_budgets.py`
- Test: `backend/tests/integration/test_hidden_names.py`

- [ ] **Step 1: Failing test** `test_budget_lines_for_hidden_categories_are_left_out`: owner sets this month's budget for Medical and Groceries; a helper on House with `budget.manage` lists only Groceries; `PUT /category-budgets/{medical}` by the helper → 404 with the existing message.
- [ ] **Step 2: Run** — Expected: fail.
- [ ] **Step 3: Implement** — filter `list_category_budgets` by `hidden_account_ids`; in `set_category_budget`, treat a hidden account as not found.
- [ ] **Step 4: Run** the file and `-k budget` — Expected: pass.
- [ ] **Step 5: Commit** `feat(privacy): budget lines for hidden categories are left out`.

### Task 5: The article matches the app

**Files:**
- Modify: `frontend/src/articles/FamilyBudget.tsx` (the paragraph at about line 119)
- Test: `frontend/src/articles/articles.test.ts` if it checks text; otherwise read the page.

- [ ] **Step 1:** Replace the warning that category and payee names are visible to everyone with: names of categories and the people and shops you pay are shown only to people who can open a project where they are used. Keep one honest caveat: names nobody has used yet, and templates meant for every project, are seen by everyone you invite.
- [ ] **Step 2: Run** `npx vitest run src/articles` and `npx tsc --noEmit -p .` — Expected: pass.
- [ ] **Step 3: Commit** `docs(article): category and payee names now stay with their projects`.

### Task 6: Whole-feature check

- [ ] Full server suite, full vitest and `npm run build`, run in parallel. Ruff on the changed files (only E501 accepted).
- [ ] Browser check as a helper on House: Accounts and the entry form don't offer Medical; payee picker lacks Dr Mehta; Rules screen shows only the Shoprite rule; budget page lacks Medical. Owner sees all.
- [ ] Ledger complete; then the whole-branch review.
