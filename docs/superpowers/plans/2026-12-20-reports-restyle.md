# Reports restyle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every report the new table look, quick periods and Values/Changes, and give the five family reports their own touches.

**Architecture:** Front-end only. New pure helpers in `src/lib/reportLook.ts` (group colours, changes, holding trend points) and two new presets in `src/lib/periods.ts`; `ReportTable`, `FilterBar` and the tabs in `Reports.tsx` restyled; per-report touches in `Reports.tsx` `Body` and `Investments.tsx`.

**Tech Stack:** React 18 + TypeScript, Recharts (lazy), Tailwind tokens, vitest (`--pool=threads`).

**Spec:** `docs/superpowers/specs/2026-12-20-reports-restyle-design.md`

## Global Constraints
- No backend change; same endpoints and roles.
- Exports (CSV/Excel/PDF) and print unchanged; Changes view never exported.
- Drill-down links keep working in Values view; in Changes view cells are plain text.
- Main bundle within ~20 KB of 461 KB.
- Light and dark themes; phone width (table scrolls, name column fixed).
- Colour never the only signal.

## Review Focus
- Report with a single period column → no Values/Changes switch. (Task 1 test `canShowChanges`)
- Changes with null cells (account not yet tracked) → null, not a number. (Task 1)
- Split columns (primary/secondary/total parts) → changes compare like part with like part. (Task 1)
- Holding with 0–2 prices → no trend line. (Task 1)
- `last-3` / `last-6` across a year boundary. (Task 1)

---

### Task 1: Helpers

**Files:** Create `frontend/src/lib/reportLook.ts`; Modify `frontend/src/lib/periods.ts`; Test `frontend/src/lib/__tests__/reportLook.test.ts`, extend `frontend/src/lib/__tests__/periods.test.ts`.

**Produces:**
- presets `['last-3', 'Last 3 months']`, `['last-6', 'Last 6 months']` (after `last-month`); `periodRange('last-3', 2026-12-20)` → from `2026-09-21` to `2026-12-20` (same rule as `last-12`).
- `QUICK: { label: '1M'|'3M'|'6M'|'1Y'|'All'; preset: Preset }[]` = this-month, last-3, last-6, last-12, all.
- `groupColors(rows: ReportRow[]): Map<string, number>` — rows with `has_children` at the shallowest depth among such rows, in report order, get slot 0,1,2…, wrapping at `GROUP_PALETTE.length`.
- `GROUP_PALETTE: { light: string; dark: string }[]` — 8 hues.
- `canShowChanges(report: ReportData): boolean` — at least two columns that are periods (`kind` not `total`/`change`/`change_pct`/`project`/`currency`) sharing the same `part` (or no part).
- `changesOf(report: ReportData): ReportData` — for each period column, value minus the previous period column with the same `part`; first of each part and nulls → null; non-period columns unchanged; `drill` all null.
- `trendPoints(prices: { as_of: string; price: string }[]): { date: string; value: number }[] | null` — sorted by date; null when fewer than 3.

- [ ] Step 1: tests for each item above (exact values as listed; changes on a 3-month report `[100, 150, 120]` → `[null, 50, -30]`; null in the middle → null for it and the next).
- [ ] Step 2: run → FAIL. Step 3: implement. Step 4: run → PASS. Step 5: commit `feat(reports): helpers for group colours, changes, quick periods, holding trends`.

### Task 2: Shared look

**Files:** Modify `frontend/src/components/reports/ReportTable.tsx`, `FilterBar.tsx`, `Reports.tsx` (tabs, Values/Changes switch), `frontend/src/theme.css` (if needed).

- Table: chips from `groupColors`; tabular figures (`tabular-nums`, not `font-mono`); rows `py-2`; section label row when `section` changes; last non-total period column and `total` column tinted (`bg-slate-50`); `total`/`computed` rows tinted, `net_worth`/`net` rows stronger tint; negative values `text-rose-600`; in Changes mode positive `text-gain` with sign.
- Filter bar: quick chips first (pill style, active = brand), "More…" reveals the existing Period select and dates.
- Tabs: pills; family reports first, then a divider "For accountants" and Cash flow, Income, Where it went, Trial balance, Currency gains, Exchange rates.
- Values/Changes: segmented switch shown when `canShowChanges`; table receives `changesOf(report)` in Changes mode.
- [ ] tsc clean; screenshots; commit `feat(reports): new table look, quick periods, values and changes`.

### Task 3: Family report touches

**Files:** Modify `frontend/src/components/reports/Reports.tsx`, `Charts.tsx`, `frontend/src/components/Investments.tsx`; Create `frontend/src/components/reports/Sparkline.tsx` (lazy-safe, plain SVG — no Recharts).

- Net worth: hero (big figure + currency, ▲/▼ change and % over the period, owned vs owed bar) replacing the current one-line summary.
- Balance sheet: per-org remembered switch "Across months / By project" (default across months, preset `last-6` the first time) — overrides `columns` for this report only.
- Income & expenses: chart restyled to in (`gain`) / out (rose) bars + kept line; existing `net`/`savings_rate` rows highlighted.
- Spending: `CategoryBars` uses `GROUP_PALETTE` slots for top-level categories; largest shares as chips.
- Investments: holding rows show `Sparkline` from `trendPoints(getHolding(id).prices)` (query per holding, `staleTime` 5 min), gain/loss with % in `gain`/rose; portfolio "Value now" larger.
- [ ] tsc, full suite, build (bundle check), screenshots light/dark/phone for five reports + trial balance; commit `feat(reports): family report touches`.

### Task 4: Release (pre-approved)
- [ ] Merge `reports-restyle` to main `--no-ff`, build, back up to `/opt/worthwise/backup-20261220-reports/web.tgz`, deploy web, check `/health` and pages, log in memory. Do not push.
