# Dashboard: "is the family on track?" — design

Date: 2026-12-20. Status: approved by the user 2026-12-20 (default range 1Y; ring for main currency, others as rows; merge and deploy allowed once everything passes).

## Intent
The owner opens WorthWise to check whether the family is on track. The first thing they look at is
**net worth growing**; next, whether this month is within means; then goals and debts. Today the
dashboard is six plain cards and the useful charts sit two clicks deep in Reports. Inspiration:
wealthi.ai's demo dashboard (big figure + trend, breakdown bars, budget ring, monthly in/out bars).
We take the ideas, not its design.

## Goals
- Net worth hero: big figure in the main currency, change this month, change and % over a chosen
  range, trend chart with 1M / 3M / 1Y / 5Y, assets vs liabilities with a two-part bar.
- This month: money in, money out, saved, savings rate; 6-month in/out bars with a saved line.
- Budgets: ring of spent vs limit, money left, safe to spend per day for the rest of the month,
  counts of near-limit / over / on-track.
- Goals: up to three goals, nearest target date first, with progress bars.
- Debts: total owed, change this month ("paid down GH₵X"), active loans with next due.
- Where the money is: value per project as bars.
- Keep: invite card, set-up guide prompt, nominee banner, cash and bank, coming up in 30 days;
  add the five most recent entries.
- Every card links to the matching screen or report.
- Works in light (passbook) and dark (black/violet) themes and on a phone (one column, same order).

## Non-goals
- AI insights (separate project: privacy and cost questions).
- Bank logos, sync times (WorthWise does not link banks).
- Restyling the Reports screens (next step, "C").
- Any backend change.

## Anti-goals
- A number on the dashboard that disagrees with the same number in Reports.
- Showing anyone a figure they could not see in Reports (hidden parts, projects they lack access to).

## Constraints
- Honesty rule: every figure must come from real data; no invented "insights".
- Privacy: use only existing endpoints, which already apply per-project access and hidden-part
  rules. Net worth stays shown only to people who see all projects (current rule).
- Mixed currencies: reports are already converted to the main currency. Budgets keep their own
  currency; the ring adds up only budgets in the main currency and lists the rest as rows, so
  nothing is converted twice or silently dropped. Missing exchange rates keep the existing notice.

## Approaches (picked: A)
- **A. Rebuild the dashboard on existing reports** (picked). Front-end only; privacy inherited;
  several requests on open; a few figures (safe to spend, debt change) worked out in the app.
- B. New server endpoint returning the whole dashboard. One fast request, but new privacy rules,
  a backend release and the slow suite. Only if A proves slow; the screen would not change.
- C. A plus restyled Reports now. Double the work; done next, after living with the dashboard.

## Data sources (all existing)
- Net worth hero and per-project bars: `net-worth` report (series of date / assets / liabilities /
  net worth; daily ≤92 days, weekly ≤2 years, monthly beyond; `columns=project` gives one series
  per project).
- This month and 6-month bars: `profit-loss` report with `columns=month` over the last six months.
- Budgets: `/budgets` (limit, spent, over-budget) and the existing `budgetFlags`.
- Goals: `/goals` with accounts and the existing `goalProgress`.
- Debts: liabilities from the net-worth series (change since month start) and `/loans`
  (outstanding, next due).
- Recent entries: the transactions list, newest five.

## Decided calls (mine, correct if wrong)
- Range buttons 1M / 3M / 1Y / 5Y, default 1Y; "All" is not offered because the report needs a
  start date.
- Chart colours from theme tokens: brand line for net worth, `gain` for money in, rose for money
  out.
- New calculations are pure functions in `src/lib/dashboard.ts`, test-first: range change and %,
  savings rate, safe to spend per day, debt change this month, budget ring totals by currency,
  goal ordering.

## Left to the builder
Card spacing and exact chart styling within the theme; loading and empty states in the existing
style ("Nothing yet — add …" with a link).

## Done when
Unit tests for the new functions pass, full frontend suite, typecheck and build pass, and
screenshots in light, dark and at phone width look right with realistic sample data.
