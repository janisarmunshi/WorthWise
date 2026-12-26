# Monthly Plan, One Budget Screen, Cash Flow and Info Buttons Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A saved monthly plan per project (projected original/current, actual, difference) with a whole-organization total, one Budget screen replacing Budgets and Envelope, a projected/actual cash flow on Plan, and (i) info buttons that open in-app guides.

**Architecture:** New tables `plan_month`, `plan_line`, `plan_override` hold saved months, frozen originals, current figures and carry-forward edits. `app/services/plan.py` fills projections (override > recurring > 3-month average), saves a month once it starts (worker or first read), and reads actuals through the reporting engine (`ledger_rows` + `Converter`) so hidden amounts and currencies behave as in Reports. New `/plans` API; the frontend Budget and Plan screens are rebuilt on it; the envelope feature is removed.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, PostgreSQL with RLS; React 19 + TypeScript, @tanstack/react-query, vitest + testing-library.

**Spec:** `docs/superpowers/specs/2026-12-26-monthly-plan-design.md`

## Global Constraints

- Project plans in the project's `base_currency`; organization view in the organization's base currency; conversion only through `app.services.reporting.values.Converter` and `load_rate_book`; a missing rate is reported (`MissingRate` list), never guessed.
- Projected fill order per category and month: person's figure > recurring entries > 3-month average > 0 (blank). Saved `source` values: `"yours"`, `"recurring"`, `"average"`, `"none"`.
- A month is saved on its first day by the worker, or on first read on/after its first day; saving twice never duplicates (unique key + upsert-or-skip). Only the **current** month is ever saved; ended months without a saved plan stay unsaved ("Actual only").
- `original_amount` never changes after the month is saved. Edits set `amount` (current). Months that have ended are read only: edits → 409 `"This month has ended; its plan is read only"`.
- System projections use only amounts everyone may see: `BalanceView(full_amount_project_ids=frozenset())`. Actuals and every total use the viewer's `await ctx.balance_view()`.
- Edit needs `budget.manage` and `ctx.require_project_write(project_id)`; read needs `ctx.can_access_project(project_id)`; organization view needs `ctx.sees_org_wide`.
- Spending difference = projected − actual (positive = under plan); income difference = actual − projected (positive = more came in).
- Months follow `date.today()` (server date), as the recurring worker does. Period strings are `YYYY-MM`, validated with `^\d{4}-(0[1-9]|1[0-2])$`.
- Honesty rule: every claim in screens, (i) panels, guides and landing copy matches working code.
- Look: existing passbook light look and violet dark mode; reuse the existing Tailwind tokens used in `Plan.tsx`/`Budgets.tsx`.
- Frontend tests: vitest from PowerShell in `frontend/` (`npx vitest run --maxWorkers=4`); type check `npx tsc -b --noEmit`. Backend: from `backend/`, `$env:WW_TEST_DATABASE_URL="postgresql+asyncpg://worthwise:worthwise@localhost:5442/worthwise"; pytest -n 8 -q` (integration tests skip without it).
- No merge, push or deploy without the owner's word.

## Review Focus

1. A saved month's original never moves: new recurring entries, new transactions changing the average, edits and "Use suggestion" all leave `original_amount` unchanged → Task 2 `test_original_is_frozen`.
2. A member who may not see hidden split amounts: their Actual and totals exclude hidden parts, and the saved projection was built from visible amounts only → Task 3 `test_hidden_amounts_not_in_projection_or_restricted_actual`.
3. Recurring occurrence counting: weekly entry with 4 vs 5 occurrences in a month, start mid-month, end_date and max_count reached, variable (null) amount → Task 2 `test_recurring_occurrences_in_month`.
4. Missing exchange rate: a foreign-currency recurring entry falls back to the average; the organization view flags the project and leaves it out of the total → Task 2 `test_foreign_recurring_without_rate_falls_back`, Task 4 `test_org_view_missing_rate`.
5. Permissions and time: editing an ended month → 409; editor/viewer edit → 403; nominee limited to some projects gets 403 on the organization view → Task 3 `test_edit_rules`, Task 4 `test_org_view_needs_org_wide`.

---

### Task 1: Tables and migration

**Files:**
- Create: `backend/app/models/plan.py`, `backend/migrations/versions/0034_monthly_plan.py`
- Modify: `backend/app/models/__init__.py` (register), `backend/app/models/budget.py` (add `carry_forward`)
- Test: `backend/tests/integration/test_plan_tables.py`

**Interfaces:**
- Produces (SQLAlchemy models, all with `household_id` FK + RLS policy identical in form to `recurring_entry`'s):
  - `PlanMonth`: `id`, `household_id`, `project_id` (FK project, cascade), `period: str(7)`, `saved_at: datetime`; unique (`project_id`, `period`).
  - `PlanLine`: `id`, `household_id`, `project_id`, `period`, `account_id` (FK account), `original_amount`, `amount` (same Numeric type as `TransactionLine.primary_amount`), `source: str(10)`, `edited: bool` default false; unique (`project_id`, `period`, `account_id`).
  - `PlanOverride`: `id`, `household_id`, `project_id`, `account_id`, `from_period`, `amount`, `only_month: bool`; unique (`project_id`, `account_id`, `from_period`, `only_month`).
  - `Budget.carry_forward: bool` (server default false).

- [ ] **Step 1: Write the failing test** `test_plan_tables.py`: `test_plan_line_unique_per_month` (second insert of same project/period/account raises `IntegrityError`); `test_rls_hides_other_household_plan` (a `PlanLine` of household A is invisible under household B's RLS context, using the `env` fixture's `app_sessions`, as `test_rls_sql.py`/`test_budgets.py` set context).
- [ ] **Step 2: Run** `pytest tests/integration/test_plan_tables.py -q` — Expected: FAIL (import error).
- [ ] **Step 3: Implement** models and migration 0034 (create tables, indexes on (`project_id`,`period`), RLS enable + policy + grants to `ww_app` exactly as the migration that created `recurring_entry`; add `budget.carry_forward`). Downgrade drops them.
- [ ] **Step 4: Run** the test file and `alembic upgrade head` against the test DB — Expected: PASS.
- [ ] **Step 5: Commit** `feat(plan): tables for saved monthly plans`.

### Task 2: Projection service (fill and save)

**Files:**
- Create: `backend/app/services/plan.py`
- Test: `backend/tests/test_plan_recurring.py` (pure), `backend/tests/integration/test_plan_fill.py`

**Interfaces:**
- Consumes: Task 1 models; `app.services.recurrence.occurrence(start, frequency, interval, index) -> date`; `ledger_rows`, `Converter`, `load_rate_book`, `_period_bounds` (move to `plan.py` as `period_bounds(period) -> tuple[date, date]` and import it back in `services/budgets.py`).
- Produces:
  - `period_bounds(period: str) -> tuple[date, date]`; `next_period(period: str) -> str`; `period_of(day: date) -> str`.
  - `@dataclass Suggestion(amount: Decimal, source: str)`.
  - `recurring_month_amounts(entries: list[RecurringEntry], period: str, *, currency: str, rate: Callable[[str, str], Decimal | None], category_ids: set[uuid.UUID]) -> tuple[dict[uuid.UUID, Decimal], set[uuid.UUID]]` — (amount per category, categories skipped as variable/unconvertible). Counts every occurrence from index 0 whose date falls in the month, honouring `end_date` and `max_count`; ignores inactive entries; draft-mode entries count; only lines whose account is in `category_ids`; amount sign: natural side of the category (expense debit positive, income credit positive).
  - `async average_actuals(db, *, household_id, project_id, period) -> dict[uuid.UUID, Decimal]` — 3 complete months before `period` (fewer if the project is younger), months with no activity count as zero, `BalanceView(full_amount_project_ids=frozenset())`, Converter mode `"project"`, income and expense accounts only.
  - `async suggest(db, *, household_id, project_id, period) -> dict[uuid.UUID, Suggestion]` — override (only_month at exactly `period` beats carry with greatest `from_period <= period`) > recurring > average > none (amount 0 omitted).
  - `async ensure_saved(db, *, household_id, project_id, today: date) -> PlanMonth | None` — saves `period_of(today)` once (lines with `original_amount = amount = suggestion`, `source` set, carry-forward budgets copied to the new month with the same `limit_amount`); returns existing month if already saved; uses `INSERT ... ON CONFLICT DO NOTHING` semantics so two concurrent calls make one month.

- [ ] **Step 1: Write failing tests.**
  - Pure `test_recurring_occurrences_in_month`: monthly 1500 salary from 2026-11-15 → 1500 in `2027-01`; weekly 100 starting Fri 2027-01-01 → 500 in `2027-01` (5 Fridays), 400 in `2027-02`; start 2027-01-20 weekly → 200 in `2027-01`; `end_date` 2027-01-10 weekly from 2027-01-01 → 200; `max_count=2` weekly from 2026-12-25 → 100 in `2027-01`; line with `amount=None` → category in skipped set; inactive entry → nothing.
  - Pure `test_foreign_recurring_without_rate_falls_back`: USD entry in a GHS project with `rate` returning None → category skipped; with rate 15 → converted.
  - Integration `test_suggest_order`: category with override 2600 > recurring 2000 > average; category with only actuals 300/0/600 in the 3 prior months → average 300; project created last month → average over 1 month.
  - Integration `test_ensure_saved_once`: two `ensure_saved` calls → one `PlanMonth`, lines with `original_amount == amount`; carry-forward budget copied once.
  - Integration `test_original_is_frozen`: after saving, add a recurring entry and new transactions, edit via `set_figure` (Task 3) and `use_suggestion` → `original_amount` unchanged.
- [ ] **Step 2: Run** — Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `services/plan.py` per the Interfaces block; rate callable built from `load_rate_book` latest rate on the plan month's first day.
- [ ] **Step 4: Run** `pytest tests/test_plan_recurring.py tests/integration/test_plan_fill.py tests/integration/test_budgets.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(plan): fill and save each month's projections`.

### Task 3: Project plan API (read, edit, use suggestion, limits)

**Files:**
- Create: `backend/app/api/v1/plans.py`, `backend/app/schemas/plan.py`
- Modify: `backend/app/api/v1/budgets.py` (PATCH, DELETE), `backend/app/schemas/budget.py` (`BudgetUpdate`, `carry_forward`, period regex), `backend/app/main.py` or router registry (include `plans` router), `backend/app/services/plan.py` (`plan_view`, `set_figure`, `use_suggestion`)
- Test: `backend/tests/integration/test_plan_api.py`

**Interfaces:**
- Consumes: Task 2.
- Produces:
  - `GET /api/v1/plans/{project_id}?period=YYYY-MM` → `PlanRead {project_id, period, currency, state: "saved"|"estimate"|"actual_only", rows: [PlanRowRead], totals: {income, spending: {original, projected, actual, difference}}, net: {original, projected, actual}, limit: {budget_id, amount, carry_forward, spent} | null, missing_rates: [MissingRate], planning_since: str | null}` (`planning_since` = earliest saved month of the project, for the "Planning started in …" note). `PlanRowRead {account_id, name, kind: "income"|"expense", original: str|null, projected: str|null, source, edited, actual: str, difference: str|null, archived: bool}`. Decimal fields serialize as strings, like `BudgetRead`. Reading the current month calls `ensure_saved` first. Future months: `state="estimate"`, `original=null`, figures from `suggest`. Ended unsaved months: `state="actual_only"`, projected null. Rows with no projection and no actual are omitted.
  - `PUT /api/v1/plans/{project_id}/lines/{account_id}` body `{period, amount: str, this_month_only: bool=false}` → `PlanRead`. Current month: updates the saved line (`amount`, `source="yours"`, `edited=true`) and, unless `this_month_only`, upserts a carry override from `next_period(period)`. Future month: upserts an override at `period` (`only_month = this_month_only`). Adding a category = PUT for an account not yet in the plan.
  - `DELETE /api/v1/plans/{project_id}/lines/{account_id}?period=` ("Use suggestion") → removes overrides at/after `period` for that account; for the saved current month resets `amount` to a fresh `suggest()` value (`edited=false`, `source` from suggestion), `original_amount` untouched.
  - `PATCH /api/v1/budgets/{id}` `{limit_amount?, carry_forward?}`; `DELETE /api/v1/budgets/{id}` → 204. Same permission rules as create.
  - Service: `async plan_view(ctx, project_id, period) -> PlanRead`, `async set_figure(ctx, project_id, account_id, period, amount, this_month_only)`, `async use_suggestion(ctx, project_id, account_id, period)`.
- [ ] **Step 1: Write failing tests** (`env` fixture, `make_org`, `book`, `post_txn`, `post_lines`):
  - `test_read_current_month_saves_and_shows_actuals`: income 1500 and expense 400 posted this month → rows with actual, difference signs per Global Constraints, `state == "saved"`.
  - `test_edit_keeps_original_and_carries_forward`: PUT 2600 on current month → row `projected "2600.00"`, `original` unchanged, next month estimate shows 2600 with `source "yours"`; with `this_month_only` next month shows the suggestion.
  - `test_use_suggestion`: after PUT, DELETE → projected back to suggestion, original unchanged, next month no longer 2600.
  - `test_edit_rules`: PUT for last month → 409 with the exact message; editor role (`dev(..., "editor")`) PUT → 403; viewer GET of an accessible project → 200; nominee/member without access to the project GET → 403.
  - `test_hidden_amounts_not_in_projection_or_restricted_actual`: use the split/hidden-amount setup from `tests/integration/test_balance_visibility.py`; prior-month hidden part excluded from the saved average; a restricted member's actual excludes the hidden part, the owner's includes it.
  - `test_budget_patch_delete_and_carry`: PATCH limit and `carry_forward=true`; DELETE → 204 and gone; GET plan shows `limit`.
- [ ] **Step 2: Run** — Expected: FAIL (404s).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest tests/integration/test_plan_api.py tests/integration/test_budgets.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(plan): project plan API with edits, suggestions and limits`.

### Task 4: Organization view, worker step, cash flow API

**Files:**
- Modify: `backend/app/api/v1/plans.py`, `backend/app/services/plan.py`, `backend/app/schemas/plan.py`, `backend/app/services/recurring_worker.py`
- Test: `backend/tests/integration/test_plan_org_cashflow.py`

**Interfaces:**
- Produces:
  - `GET /api/v1/plans/organization?period=` (route declared before `/{project_id}`) → `OrgPlanRead {period, currency, projects: [{project_id, name, currency, income, spending: {original, projected, actual} (converted), missing_rates}], totals: {...}, limits: [{budget_id, amount, spent}]}` — every project, converted with Converter mode `"convert"` to the org currency; a project with missing rates is listed with `missing_rates` and excluded from totals; household-wide budgets (no project) appear in `limits`. 403 unless `ctx.sees_org_wide`.
  - `async save_current_months(today: date) -> int` in `services/plan.py`, called from `recurring_worker.run_once` for every active household (system session → per-household RLS session, same pattern as recurring generation); idempotent.
  - `GET /api/v1/plans/cash-flow?project_id=&months_back=3&months_ahead=6` (`months_ahead` in 3..12; no `project_id` = organization, needs `sees_org_wide`) → `CashFlowRead {currency, months: [{month, kind: "past"|"current"|"future", starts_with, actual_in, actual_out, projected_in, projected_out, loan_principal, ends_with_actual, ends_with_projected}]}`. Actual = movement of `is_cash` accounts (and accounts under them) in the scope's transactions, viewer's `balance_view`; `starts_with` of a month = cash balance at its first day; projected in/out = plan income/spending totals (saved current month, estimates for future months); `loan_principal` = principal part of scheduled `LoanInstallment`s due in the month for loans in scope; future `starts_with` = previous `ends_with_projected`; current month `ends_with_actual` = today's balance.
- [ ] **Step 1: Write failing tests:** `test_org_view_totals_converted` (GHS project + USD project, rate added → totals in org currency); `test_org_view_missing_rate`; `test_org_view_needs_org_wide` (nominee limited to one project → 403); `test_worker_saves_current_month_once` (`run_once(today=...)` twice → one `PlanMonth` per project); `test_cash_flow_projected_and_actual` (cash 1000 at month start, actual income/expense posted, plan totals → expected numbers for past, current and two future months, loan principal line from a loan with a scheduled instalment).
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `pytest tests/integration/test_plan_org_cashflow.py -q` then the whole backend suite `pytest -n 8 -q` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(plan): organization total, monthly save in the worker, cash flow`.

### Task 5: Remove the envelope budget

**Files:**
- Delete: `backend/app/api/v1/category_budgets.py`, `backend/app/services/envelope.py`, `backend/app/models/category_budget.py`, its schema module, `frontend/src/components/EnvelopeBudget.tsx`
- Create: `backend/migrations/versions/0035_drop_envelope.py`
- Modify: router registry, `models/__init__.py`, `enums.py` (remove carryover enum only if unused elsewhere), `frontend/src/App.tsx` (remove tab), `frontend/src/lib/permissions.ts` (+ its test), `frontend/src/lib/api.ts` (remove envelope calls)
- Test: `backend/tests/integration/test_drop_envelope.py`

- [ ] **Step 1: Write failing test** `test_drop_refuses_when_rows_exist`: calling the migration's `guard(connection)` helper with a row present raises `RuntimeError("category_budget has rows; export them before dropping")`; with none it returns. Frontend: update `permissions.test.ts` to expect no `envelope` screen.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** removal and migration 0035 (`upgrade`: `guard(op.get_bind())` then drop table and enum type; `downgrade` recreates the table as in its creating migration).
- [ ] **Step 4: Run** backend `pytest -n 8 -q`, frontend vitest and `tsc` — Expected: PASS, no references to `envelope`/`category_budget` left (`grep -ri "envelope\|category_budget" backend/app frontend/src` only finds landing copy fixed in Task 9).
- [ ] **Step 5: Commit** `refactor: remove the envelope budget`.

### Task 6: Info button and in-app guide panel

**Files:**
- Create: `frontend/src/components/InfoButton.tsx`, `frontend/src/components/GuideDrawer.tsx`, `frontend/src/lib/info.ts`
- Modify: `frontend/src/components/landing/guides.ts` (add `'plan'` to `GuideId`, rewrite `budgets`, add `plan` guide — copy per Task 9 rules)
- Test: `frontend/src/components/__tests__/infoButton.test.tsx`

**Interfaces:**
- Produces:
  - `type InfoId` and `INFO: Record<InfoId, { title: string; what: string; how: string[]; example: string; guide?: GuideId }>` in `lib/info.ts` (all wording in this one file).
  - `<InfoButton id={InfoId} />` — button with `aria-label={`About ${title}`}`, opens a panel (role `dialog`, labelled by the title) showing What it is / How to use it / Example and, when `guide` is set, a "Read the guide" button; closes on Escape, outside click and a Close button; focus moves into the panel and returns to the (i) button.
  - `<GuideDrawer guide={GuideId | null} onClose />` rendering `GUIDES` content inside the app; `InfoButton` opens it on "Read the guide".
- [ ] **Step 1: Write failing tests:** opens on click and shows the three headings and example; Escape closes and focus returns; "Read the guide" opens the guide title in the drawer; no guide link when `guide` is unset.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** vitest + tsc — Expected: PASS.
- [ ] **Step 5: Commit** `feat(help): info buttons and in-app guides`.

### Task 7: Budget screen

**Files:**
- Rewrite: `frontend/src/components/Budgets.tsx`
- Create: `frontend/src/lib/budgetPlan.ts`
- Modify: `frontend/src/lib/api.ts` (wwApi: `getPlan`, `setPlanFigure`, `useSuggestion`, `getOrgPlan`, `updateBudget`, `deleteBudget`), `frontend/src/lib/info.ts` (entries below), `frontend/src/App.tsx` (tab label "Budget")
- Test: `frontend/src/lib/__tests__/budgetPlan.test.ts`, `frontend/src/components/__tests__/budgets.test.tsx`

**Interfaces:**
- Consumes: Task 3/4 API shapes; `InfoButton`.
- Produces: `budgetPlan.ts`: `shiftPeriod(period: string, by: number): string`, `isEditable(period: string, today: string): boolean`, `overPlan(row): boolean` (spending: actual > projected; income: actual < projected).
- Screen: scope select (each accessible project; "Whole organization" only when the user sees the whole organization), month arrows, state note ("Estimate until the month starts" / "Planning started in <release month>; earlier months show actual only"), spending-limit bar ("Spending limit X · planned Y · spent Z", edit / remove / carry forward), Income and Spending tables (Category, Projected with "originally N" when edited, source label Yours/Recurring/Average, Actual, Difference, over-plan highlight), inline edit with "This month only" checkbox and "Use suggestion", "Add a category". Organization scope: project rows with totals, expandable to that project's rows, read only, missing-rate note.
- Info entries: `budget.screen`, `budget.projected`, `budget.actual`, `budget.difference`, `budget.source`, `budget.limit`, `budget.thisMonthOnly`, `budget.organization` (guide `budgets`), each with a GHS example.
- [ ] **Step 1: Write failing tests:** `budgetPlan.test.ts` (shiftPeriod across years, isEditable for past/current/future, overPlan both kinds); `budgets.test.tsx` with mocked `wwApi`: renders rows with "originally 2,100.00" on an edited row; editing calls `setPlanFigure(project, account, {period, amount, this_month_only})`; past month shows no edit controls; organization scope hidden for a user without whole-organization access; (i) on the screen title opens its panel.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** vitest + tsc — Expected: PASS.
- [ ] **Step 5: Commit** `feat(budget): one Budget screen with the monthly plan`.

### Task 8: Plan screen cash flow and dashboard ring

**Files:**
- Modify: `frontend/src/components/Plan.tsx` (replace `Forecast` with `CashFlow`), `frontend/src/lib/plan.ts` (remove forecast helpers no longer used; keep goal helpers), `frontend/src/lib/dashboard.ts` (`budgetRing`), `frontend/src/components/Dashboard.tsx`, `frontend/src/lib/api.ts` (`getCashFlow`), `frontend/src/lib/info.ts`
- Test: `frontend/src/components/__tests__/cashFlow.test.tsx`, existing dashboard/plan lib tests updated

**Interfaces:**
- `CashFlow`: scope select (projects; whole organization when allowed), months-ahead select 3/6/9/12, table Month / Starts with / Money in / Money out / Loan principal / Ends with; current month shows Projected, Actual and Difference sub-columns; note "Card spending counts when you spend, not when the card is paid."
- `budgetRing(budgets, plans, period, currency, today)` — `plans: { project_id, currency, planned_spending, spent }[]` from the organization plan; a project with no limit that month uses its planned spending as its limit.
- Info entries: `plan.screen`, `plan.cashFlow`, `plan.startsWith`, `plan.endsWith`, `plan.projectedVsActual`, `plan.goals` (guide `plan`).
- [ ] **Step 1: Write failing tests:** cash flow renders past/current/future rows from mocked `getCashFlow` with the current month's three sub-columns; `budgetRing` uses planned spending for a project without a limit.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** vitest + tsc — Expected: PASS.
- [ ] **Step 5: Commit** `feat(plan): projected and actual cash flow`.

### Task 9: Website and guide copy

**Files:** `frontend/src/components/landing/features.ts`, `frontend/src/components/landing/guides.ts`, any test pinning their text.

- [ ] **Step 1: Write failing test** in `frontend/src/components/__tests__/landingCopy.test.ts`: no feature or guide text contains "envelope"; the budgets guide does not contain "limit for each category"; a `plan` guide exists.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Rewrite:** feature "Category and envelope budgets" → "Monthly budget plan — The app suggests each month's income and spending from your recurring entries and recent months; you adjust it and compare with what happened."; budgets guide describes the Budget screen as built (projected/original/actual, carry forward, this month only, spending limit, whole organization); `plan` guide describes cash flow and goals. Keep "Over-budget alerts" marked planned.
- [ ] **Step 4: Run** vitest — Expected: PASS.
- [ ] **Step 5: Commit** `docs(site): describe the monthly plan honestly`.

### Task 10: (i) on every other screen and important fields

**Files:** `frontend/src/lib/info.ts`, each tab component in `frontend/src/App.tsx`'s `TABS`, plus the field components below.

- Screen-level `<InfoButton>` next to the title of every remaining tab (one `INFO` entry each, guide linked where one of `GuideId` fits).
- Field-level `<InfoButton>` on: exchange rate entry (`currencies`), project picker in the transaction form (`projects`), split / hidden amount fields (`sharing`), recurring frequency (`recurring`), loan schedule (`loans`), opening balance (`entries`), reconcile statement balance (`entries`).
- [ ] **Step 1: Write failing test** `frontend/src/lib/__tests__/infoCoverage.test.ts`: every `TABS` key has an `INFO` entry `<key>.screen`; every `guide` value exists in `GUIDES`; every entry has non-empty what/how/example.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all vitest + tsc + `npm run build`; grep `frontend/dist` (or the build out dir) for `localhost` and compare with the previous build's mentions — Expected: PASS, same mentions.
- [ ] **Step 5: Commit** `feat(help): info on every screen and important fields`.
