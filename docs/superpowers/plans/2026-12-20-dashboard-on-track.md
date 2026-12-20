# Dashboard "on track" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the dashboard so the owner sees at a glance whether the family is on track, led by net worth growth.

**Architecture:** Front-end only. New pure functions in `src/lib/dashboard.ts` turn existing report/budget/goal/loan data into card figures; new card components under `src/components/dashboard/`; `Dashboard.tsx` composes them in the agreed order. Charts use the Recharts already in the app.

**Tech Stack:** React 18 + TypeScript, TanStack Query, Recharts, Tailwind theme tokens, vitest.

**Spec:** `docs/superpowers/specs/2026-12-20-dashboard-on-track-design.md`

## Global Constraints
- No backend change; only existing endpoints (`getReport`, `listBudgets`, `listGoals`, `listAccounts`, `listLoans`, `searchTransactions`).
- Net worth (hero, project bars, debts) only when `seesAllProjects` (existing rule).
- Range buttons 1M / 3M / 1Y / 5Y, default 1Y.
- Budget ring adds only budgets in the main currency; other currencies listed as rows.
- Colours from tokens: brand (`emerald`) for the net worth line, `gain` for money in, `rose` for money out.
- Every card has a link to its screen (`goToTab`).
- No figure is invented; missing data shows "—" or an empty state, never NaN.

## Review Focus
- New org with no entries: empty series, zero totals → no NaN, no divide-by-zero, empty states. (Task 1 tests)
- Net worth starting at 0 or negative → percent change is null, amount change still shown. (Task 1)
- Budgets with `spent: null` or another currency → excluded from the ring, listed as rows. (Task 1)
- Goals without a target date → after dated goals. (Task 1)
- Nominee / limited member → no net worth, debts or project bars; month card and budgets still work. (Task 2, screenshot check)

---

### Task 1: Figures for the cards

**Files:** Modify `frontend/src/lib/dashboard.ts`; Test `frontend/src/lib/__tests__/dashboardOnTrack.test.ts`

**Interfaces — Produces** (all money values are decimal strings, as elsewhere):
- `type Range = '1M' | '3M' | '1Y' | '5Y'`
- `rangeStart(today: string, range: Range): string` — today minus 1/3/12/60 months (same day, clamped to month end).
- `type Point = { date: string; assets: string; liabilities: string; net_worth: string }`
- `seriesChange(points: Point[]): { start: string; end: string; change: string; percent: number | null }` — first vs last point; percent rounded to 1 dp, null when start ≤ 0 or fewer than 2 points; empty → all "0".
- `debtChange(points: Point[], monthStart: string): { owed: string; paidDown: string }` — owed = last liabilities; paidDown = liabilities at the last point before `monthStart` (else first point) minus owed.
- `monthFlows(report: ReportData | undefined): { month: string; income: string; spent: string; saved: string }[]` — one per column whose `date_from` and `date_to` are in the same month and whose key is not `total`; rows `total:income`, `total:expense`, `net`.
- `savingsRate(income: string, saved: string): number | null` — whole percent; null when income ≤ 0.
- `budgetRing(budgets: Budget[], period: string, currency: string, today: string)` → `{ limit, spent, left: string; perDay: string | null; over: number; near: number; onTrack: number; others: Budget[] }` — main-currency budgets of `period` with non-null spent; perDay = left ÷ days left in month including today, null when left ≤ 0; near = ≥80% and not over; others = this period's budgets in other currencies.
- `goalOrder<T extends { goal: Goal; progress: GoalProgress }>(items: T[], n = 3): T[]` — not reached first by target date (null last), then reached; first n.
- `projectValues(report: ReportData | undefined): { key: string; label: string; value: string }[]` — last point of each series except key `total`, largest first.

- [ ] Step 1: Write tests: `rangeStart('2026-12-20','1Y')==='2025-12-20'`, `rangeStart('2026-03-31','1M')==='2026-02-28'`; `seriesChange([])` → change '0', percent null; start 100000 end 112000 → change '12000', percent 12; start 0 → percent null; `debtChange` with liabilities 300 on 11-30 and 250 today, monthStart '2026-12-01' → owed '250', paidDown '50'; `savingsRate('31000','18600')===60`, `savingsRate('0','-5')===null`; `budgetRing` with a GHS budget 1000/400, a GBP budget, a null-spent one on '2026-12-20' → limit '1000', spent '400', left '600', perDay '50' (12 days), others length 1; over-limit budget → perDay null; `goalOrder` puts dated before undated before reached; `monthFlows` and `projectValues` on a hand-built `ReportData`.
- [ ] Step 2: `npx vitest run src/lib/__tests__/dashboardOnTrack.test.ts` → FAIL (not exported).
- [ ] Step 3: Implement using `toUnits` (bigint, 4 decimals) for money maths, formatting back with 4-decimal strings trimmed like existing helpers.
- [ ] Step 4: Run the test → PASS.
- [ ] Step 5: Commit `feat(dashboard): figures for net worth range, month flows, budget ring, goals, debts`.

### Task 2: The new dashboard

**Files:** Create `frontend/src/components/dashboard/{NetWorthHero,MonthCard,BudgetRing,GoalsCard,DebtsCard,ProjectsCard,RecentCard}.tsx`; Modify `frontend/src/components/Dashboard.tsx`.

**Interfaces — Consumes:** Task 1 functions; `goalProgress` from `@/lib/plan`; existing `cell`, `cashAccounts`, `upcoming`, `loanUpcoming`, `cardDues`.

Queries: hero series = `getReport('net-worth', { date_from: rangeStart(today, range), date_to: today, currency_view: 'mine', columns: 'project' })` (gives the total series plus one per project); this-month change keeps the existing month `net-worth` query; month card = `getReport('profit-loss', { date_from: first day of the month five months back, date_to: today, currency_view: 'mine', columns: 'month' })`; recent = `searchTransactions({ limit: 5, offset: 0 })`.

Order (one column on phones): nominee banner/invite/set-up prompt (as now) → **NetWorthHero** (big total, ▲/▼ this month in `gain`/`rose`, range change + %, area chart, range buttons, assets vs liabilities two-part bar) → **MonthCard** (in / out / saved / savings rate, 6-month bars in/out + saved line) | **BudgetRing** (SVG ring, left, safe to spend per day, counts, other-currency rows) → **GoalsCard** | **DebtsCard** (owed, paid down this month, active loans with outstanding and next due) → **ProjectsCard** (bars per project) → Cash and bank | Coming up → credit cards (as now) → **RecentCard** (date, description or payee, project name; no amounts, so hidden parts never need handling here).

- [ ] Step 1: Build the components and wire `Dashboard.tsx`; drop the old "Budgets this month" and the two top cards they replace.
- [ ] Step 2: `npx tsc --noEmit -p .` → no errors.
- [ ] Step 3: Screenshots with sample data (scratchpad `appshot.py`, extended with series, monthly P&L, budgets, goals, loans, transactions) at 1280 light, 1280 dark, 390 dark → cards in agreed order, no NaN, charts readable.
- [ ] Step 4: Full `npx vitest run`, `npm run build` → green.
- [ ] Step 5: Commit `feat(dashboard): on-track dashboard led by net worth growth`.

### Task 3: Release (user pre-approved)
- [ ] Merge `dashboard-on-track` into main (`--no-ff`), build, back up `/var/www/worthwise` to `/opt/worthwise/backup-20261220-dashboard/web.tgz`, extract, check `/health` and pages 200, log in deploy memory. Do not push.
