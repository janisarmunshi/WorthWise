# Reports restyle — design

Date: 2026-12-20. Status: approved by the user 2026-12-20 (merge and deploy allowed once everything passes).

## Intent
After the new dashboard, the Reports screen should feel like the same product and answer the
owner's follow-up questions ("where did net worth come from?", "what moved this month?"). Reference:
wealthi.ai's balance sheet and investments views (group colour chips, quick periods, Values /
Changes, highlighted latest column, trend lines per holding). We take the ideas, not its design.

## Scope (user's choice)
- Full treatment: **Net worth, Balance sheet, Income & expenses, Spending, Investments.**
- New look only (via the shared table and filter bar): Cash flow, Income, Where it went, Trial
  balance, Currency gains, Exchange rates.

## Goals
1. **Shared table** (`ReportTable`), used by every report:
   - rounded card, softer row lines, more row height, numbers in tabular figures (not monospace);
   - a colour chip before each top-level group row (depth 1 headings with children), colours from a
     fixed palette assigned in account-code order, so a group keeps its colour across reports and
     periods;
   - name column stays fixed while scrolling sideways (already) with a shadow edge;
   - the last period column (or the "Total" column) highlighted;
   - total and net worth rows highlighted (net worth / net row tinted);
   - section labels (Assets, Liabilities, Income, Expenses) as small headings;
   - negative values in rose, positive "change" values in `gain`; ordinary values stay neutral.
2. **Quick periods** in the filter bar: chips 1M (this month), 3M, 6M, 1Y (last 12 months), All,
   and "More…" opening the existing period list and dates. Adds presets `last-3` and `last-6`.
3. **Values / Changes switch** on reports whose columns are periods (months/quarters/years) or
   compare columns: Changes shows each column minus the one before (first shows "—"). Exports
   always export Values (the server's figures).
4. **Net worth:** hero like the dashboard (big figure, change and % over the period, owned vs owed
   bar) above the existing chart and table.
5. **Balance sheet:** opens across months (last 6 months, month columns) the first time; a
   "Across months / By project" switch for this report only, remembered per organization.
6. **Income & expenses:** in/out bars per period with a kept line, plus a "Kept" and "Savings
   rate" row under the table.
7. **Spending:** category bars use the same group colours; largest shares shown as chips.
8. **Investments:** each holding row gets a small trend line from its recorded prices when it has
   at least three; gain/loss in `gain`/rose with %; portfolio total on top.
9. Report tabs become pill-style (same as dashboard range buttons); accountant reports grouped
   after a divider labelled "For accountants".

## Non-goals
- Any backend change or new endpoint.
- New report types, AI, bank sync.
- Changing what any figure means, drill-down behaviour, or CSV / Excel / PDF exports (print keeps
  the plain look).

## Anti-goals
- A figure in Reports disagreeing with the dashboard or the export.
- A trend line implying history that was never entered.
- Colour as the only signal (chips sit next to names; changes also carry ▲/▼ or a sign).

## Constraints
- Privacy and access unchanged: same endpoints, same roles; hidden parts handled by the server.
- Main bundle must not grow noticeably (charts stay in lazily loaded code).
- Light (passbook) and dark (black/violet) themes; phone width works (table scrolls, name fixed).
- Contrast: chip colours are decoration next to text; text stays in text tokens.

## Approaches (picked: A)
- **A. Upgrade the shared table and filter bar, then per-report touches** (picked). Every report
  improves together; numbers can't drift.
- B. New family report screens beside the old ones. Rejected: two places, figures could disagree.
- C. Look only. Rejected: drops quick periods, Values/Changes and trend lines.

## Decided calls (mine)
- Palette for group chips: eight hues validated for colour-blind separation (dataviz validator),
  light and dark variants; a ninth group reuses from the start (groups are named, so no confusion).
- Changes are computed in the app from the report's own columns (pure, tested).
- Investments trend lines: one request per holding, only for holdings shown, cached; hidden when
  fewer than three prices.

## Done when
Unit tests for new pure functions (quick-period ranges, changes, group colours, holding trend
eligibility) pass; full suite, typecheck and build pass; main bundle within ~20 KB of today;
screenshots light/dark/phone of each of the five reports and one accountant report look right.
