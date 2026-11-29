# WorthWise reports rebuild: statements, filters and drill-down (design)

Date: 2026-11-29. Status: builder-checked, revised (section 18), Stage 0 answered (section 19). Approved for building.
Roadmap: `docs/2026-10-18-worthwise-product-roadmap.md`, Phase 2, plus the direction update of
2026-11-29 in the same file. This is project 1 of 4 in that update.

Items marked *my call* were decided by the designer, not by the owner. The owner can overrule
any of them before the build starts.

## 1. Intent

The Reports tab today is three hand-drawn charts and a date range. It has no profit and loss, no
balance sheet, no drill-down and no filters. Some of its numbers are also wrong (section 2).

WorthWise will be sold worldwide as a family portfolio tracker. A user may live in one country,
earn in a second and hold assets in a third. The product must therefore work with any currency
and any country, with none treated as special (section 13).

The owner is the first user and an example of this: a living allowance in Ghana, salary and
expenses in the UAE, and family, property and investments in India. Each is a WorthWise project
with its own currency. He needs each project's statements on its own, in that project's
currency, and one combined view in the currency of his own country. These statements are also
what a nominee will read after a handover. They must be correct and traceable.

**Who it serves:** the organization owner and admins reading the books. Editors and viewers see
the reports their project access allows. Each member can read reports in their own currency.

**Success:** the owner can:
1. Open Reports, pick "This financial year" and "All projects" in his own currency, and read a profit and loss and a balance sheet that agree with each other.
2. Switch to "Project currency" and see each project side by side in its own currency.
3. Switch to "As entered" and see the figures in the currencies the entries were made in, with no conversion.
4. Enter a transaction in a currency other than its project's by choosing the currency; the rate comes from the rates table.
5. Click any figure and see the ledger entries behind it.
6. Post a refund and see spending go down, not up.

## 2. What is wrong today (verified in code)

1. **Debit and credit are ignored.** `cash_flow_report`, `spending_report` and `calendar_report` in `backend/app/api/v1/reports.py` add `TransactionLine.amount` without reading `direction`. Amounts are stored non-negative, so a refund to an expense account increases spending.
2. **Currencies are added together.** Net worth has no reporting currency. Heading totals on the Accounts tab also add balances in different currencies.
3. **A missing exchange rate is silent.** `_convert_or_original` returns the unconverted amount and adds it to the total.
4. **Hidden amounts leak.** Reports read `TransactionLine.amount` directly instead of `visible_amount(view)`, so a member without shadow visibility sees totals that include shadow amounts.
5. **Net worth runs one query per day** in the range.
6. **The screen offers none of the options the API has** (projects, currency, day/week/month).

## 3. Goals

1. One reporting engine that every report uses, so the statements tie to each other.
2. Statements: trial balance, profit and loss, balance sheet, cash flow statement.
3. Analysis: net worth over time, spending analysis, income analysis, and an income-to-spending flow diagram.
4. One filter bar for all reports: period presets, comparison, columns, projects, currency view, account depth.
5. Drill-down from any figure to its ledger entries.
6. Export to CSV and Excel, and a print layout that saves cleanly as PDF.
7. Fix every defect in section 2, including the Accounts tab heading totals.
8. A small screen to view and add exchange rates, because none exists today.
9. Three ways to view any report: as entered, in project currency, or in the reader's own currency (or any other).
10. Exchange rates maintained once, in a rates table with "valid from" dates; a posted entry keeps the amount converted from it.
11. No country or currency treated as special anywhere in the product.

## 4. Non-goals

- **Dashboard** (project 4).
- **Holdings, market prices, returns and allocation** (project 2). Until then the balance sheet shows book values from the ledger.
- **Nominees, inactivity alerts and vault encryption** (project 3).
- **Automatic exchange-rate feed** (roadmap Phase 7). Rates are entered by hand on the new screen. The on-or-before lookup means one rate a month per currency pair is enough to start.
- **Budget against actual, forecasting, scheduled or emailed reports.**
- **Tags.** WorthWise has no tags. Grouping is by account, payee and project.
- **Day book and general ledger as separate reports.** The Transactions tab search and the account ledger already cover them.
- **Page addresses (routing).** Reports stay inside today's tab layout (roadmap Phase 9).
- **Server-generated PDF.**
- **Tax reports.**

## 5. Anti-goals

The build has failed, even if it runs, when any of these is true:

- A figure cannot be traced to the entries behind it.
- Amounts in different currencies are added without conversion, or a missing rate is hidden.
- A member sees, or can work out, a shadow amount they are not allowed to see.
- Two reports disagree about the same number (for example, profit and loss net and the balance sheet surplus).
- A report computes its own totals outside the shared engine.

## 6. Approaches considered

- **A. Patch the three existing charts.** Quickest. Rejected: still no statements, and each report keeps its own arithmetic, which is how defect 1 arose.
- **B. One shared reporting engine in the backend (chosen).** Every report is built from the same per-account totals, in one reporting currency, in the caller's visible amounts. The owner left the method to the designer; this is *my call*.
- **C. Compute reports in the browser from downloaded entries.** Rejected: hidden amounts would have to be sent to the browser, which breaks the shadow rule.

## 7. The reporting engine

A new backend module, pure where possible, used by every report endpoint. Its rules:

### 7.1 Which lines count

- Transactions with `status = posted` and `deleted_at IS NULL`. Voided and draft entries never count.
- Opening entries count like any other entry.
- Amounts are always `visible_amount(view)` with `view = await ctx.balance_view()`, and `view_conditions(view)` always applies. This is the same rule the account ledger uses.
- The project filter is always clamped to the caller's accessible projects, exactly as `_project_filter` does today. An empty intersection gives an empty report, never all projects.
- If the caller turns on "primary amounts only" (7.6), the engine uses `primary_amount` for every line.

### 7.2 Signs

A line's signed amount follows the account's `normal_balance`: debit minus credit for debit-normal
accounts, credit minus debit for credit-normal accounts. This is `_net_for_account` in
`app/services/balances.py`. A positive figure therefore means "more of what this account
normally holds": more expense, more income, more asset, more liability.

### 7.3 Currency

Every transaction has one currency, and all its lines are in that currency. It need not be the
project's currency.

**Three currencies matter for any entry:**

- **Transaction currency:** the currency the entry was made in. The user picks it on the entry form, pre-filled with the project's currency. It is the only currency input.
- **Project currency:** the base currency of the entry's project. Every project has one (section 11).
- **Reader's currency:** the currency a member chooses to read reports in. It is saved per member and defaults to the household base currency.

**Rates table.** Every rate is maintained in one table, each with a "valid from" date, like SAP
table TCURR. A rate applies from that date until a newer one for the same pair. Owners and admins
maintain it. Nobody types a rate on a transaction.

**Rate lookup** for a pair on a date:
1. Take the rates with "valid from" on or before the date.
2. Household rates beat global ones.
3. Between the direct pair and the inverse pair, the more recent "valid from" wins; on the same date, direct wins.
4. When neither exists, convert through the household base currency, each leg by the same rules.

**The converted amount is kept.** When an entry is posted whose currency differs from its
project's, the server looks up the rate on the entry's date and stores it on the entry
(`project_rate`). Later changes to the rates table do not change that entry's project-currency
amount. To change it, use Correct, which looks the rate up again.

- Posting is refused when no rate exists; the message names the pair and the date. A draft needs none.
- A reversal copies the original's stored rate, so the two cancel exactly. If the original has none (posted before this change), the reversal stores the rate for the original's date.
- Opening entries and CSV import follow the same rule. An import with any row lacking a rate is refused as a whole and lists those rows.
- Entries posted before this change have no stored rate. They convert by the rates table on their date until corrected.

**Currency view.** Every report is requested in one of these views:

| View | What the reader sees |
|---|---|
| As entered | No conversion. One column per transaction currency and no total across currencies. Each currency's column ties on its own |
| Project currency | Each project's figures in that project's currency. If the selected projects share one currency, the report reads as a single-currency report. If they differ, the report shows one column per project, each in its own currency, and no total across them |
| My currency | Everything converted into the reader's currency and totalled |
| Another currency | Everything converted into any currency the reader picks from the catalog |

In "As entered" and in "Project currency" with differing currencies, the Columns and Compare
filters are not available, because the columns are already taken. Tables show every column.
Charts and headline figures show one column, chosen from a picker.

**Movement value** (income, expenses and every other movement within a period):

1. If the target currency is the transaction currency, the original amount.
2. Otherwise convert to project currency by the stored rate (or the rates table on the entry's date when there is none).
3. If the target is not the project currency, convert from project currency to the target by the rates table on the entry's date.

**Closing value** (balances of asset and liability accounts as of a date): the balance held in
each transaction currency, converted to the target currency by the rates table on that date.

**Missing rate: no currency is ever dropped.** When a report needs any rate that is not in the
table, it shows no figures at all. It lists each missing pair with the date a rate is needed from,
and links to the rates table. A zero balance needs no rate. "As entered" needs no rates, so it
always works. There is no fallback to a later rate.

**What a rate change restates.** Closing values and reader's-currency figures of past reports,
and entries posted before this change. It does not change the project-currency movement figures
of entries with a stored rate. `Transaction.fx_rate_id` is not used.

### 7.4 Account tree and depth

- Reports show the chart of accounts as a tree. A heading's figure is its own plus all descendants'.
- "Depth" collapses the tree: at depth 2, anything deeper is summed into its depth-2 ancestor.
- **Nothing is hidden.** If a heading has lines posted directly to it (from before it became a heading), the tree shows them as a child row named "(posted directly to *heading name*)". Inactive accounts with a non-zero figure are always shown.
- Rows whose figures are all zero are hidden by default. A filter option shows them.

### 7.5 Who may see which report

- **Reports that show balances** (trial balance, balance sheet, cash flow statement, net worth) require access to all projects, as net worth does today under ruling R23. Members restricted to some projects get 403 with the existing message pattern. *My call:* keep R23 unchanged; relaxing it is a separate decision.
- **Reports that show period movements** (profit and loss, spending analysis, income analysis, calendar) are open to any member, clamped to their projects.
- A caller with all-project access can still filter any report to chosen projects. The balance sheet of one project balances, because each transaction belongs to exactly one project.

### 7.6 Shadow amounts

- A caller who cannot see full amounts in every included project gets figures in visible amounts only, and the response carries `restricted: true`. The flag is set whenever the caller is restricted in any included project, whether or not any entry is split, so it never reveals which entries have hidden parts.
- For a restricted caller the visible amounts may not balance. The screen then shows the note "Some amounts are hidden from you, so totals may not balance" and does not show any "balanced" confirmation.
- A caller who sees full amounts everywhere gets a "primary amounts only" switch, for showing the screen to someone else. It gives the same result a restricted caller would get.
- No response field, export or error message may carry a full amount to a restricted caller.

### 7.7 Speed

- No query per day, per account or per line. Each report uses a small fixed number of grouped queries regardless of range length.
- Target: any report over a full year for a household with 50,000 posted lines returns in under one second on the production server.

## 8. The reports

All reports share the filter bar (section 9). Section 14 gives exact formulas where the wording
here could be read two ways.

### 8.1 Trial balance

- As of the period's end date.
- One row per account with its closing balance in a Debit or Credit column, converted at movement rates.
- Totals of the two columns, and a "Balanced" tick or an "Out of balance by *x*" warning. With movement rates the columns are equal to within 0.01 for an unrestricted caller.

### 8.2 Profit and loss (labelled "Income and expenses")

- For the period.
- Sections: Income, then Expenses, each as the account tree, then **Net** (income minus expenses) and **Savings rate** (net divided by income, shown only when income is above zero).
- Supports comparison and columns (section 9).

### 8.3 Balance sheet

- As of the period's end date.
- **Assets** and **Liabilities** as account trees at the closing rate.
- **Net worth** = assets minus liabilities, shown as the headline figure.
- **Equity** section:
  - Equity accounts, at movement rates.
  - "Surplus from earlier years": income minus expenses up to the day before the current financial year starts, at movement rates.
  - "Surplus this financial year": income minus expenses from the financial year start to the as-of date, at movement rates.
  - "Exchange difference": the gain or loss from holding balances in a currency other than the one the report is shown in. It is computed as (assets minus liabilities at closing values) minus (assets minus liabilities at movement values). It is shown only when it is not zero, and never in the "As entered" view.
- Total equity then equals net worth. The screen shows a "Balanced" tick for unrestricted callers.
- The books are never closed at year end, so the two surplus rows are computed, not stored.
- Supports comparison with an earlier date and columns.

### 8.4 Cash flow statement

- For the period.
- **Cash accounts** are accounts flagged "cash or bank" (section 11), plus all their descendants.
- **Opening cash:** balance of cash accounts on the day before the period, at that day's closing rate.
- **Movements:** take every transaction in the period that has at least one line on a cash account. Each of its lines on a non-cash account is a cash movement under that account, with the opposite sign to its effect on cash. Transfers between two cash accounts cancel out and do not appear.
- Movements are grouped by the non-cash account's type:
  - Income received (income accounts).
  - Spending paid (expense accounts).
  - Investments and assets (non-cash asset accounts).
  - Loans and cards (liability accounts).
  - Owner and opening (equity accounts).
- Each group shows its account tree, cash in, cash out and net.
- **Exchange difference on cash:** closing cash minus opening cash minus all movements. Shown only when not zero.
- **Closing cash:** balance of cash accounts on the period's end date at the closing rate. Opening cash plus movements plus exchange difference equals closing cash.
- Known simplification: a transaction that mixes cash and non-cash payment (for example, part cash and part credit card) shows the whole expense as spending and the card part as cash in under Loans and cards. The net is right.

### 8.5 Net worth over time

- A line or area chart of assets, liabilities and net worth across the period, each point at that date's closing rate.
- Point spacing chosen from the range: daily up to 92 days, weekly up to 2 years, monthly beyond. The last point is always the period's end date.
- Headline: net worth at the end, and the change over the period as an amount and a percentage.
- Below the chart: a table of second-level asset and liability groups at the start and end, with change. Each figure drills down.

### 8.6 Spending analysis and income analysis

One screen with a switch between spending (expense accounts) and income (income accounts).

- **Group by:** category (account tree), payee, project, or month.
- Each row: amount, share of total, and the comparison figure and change when comparison is on.
- **Payee grouping** uses the transaction's payee name, then its free-text counterparty, then "No payee".
- A bar chart of the rows, largest first, and a monthly trend chart for the period.
- Clicking a category row with children expands it. Clicking an amount drills down.

### 8.7 Where the money went (flow diagram)

- Income sources on the left, flowing into total income, flowing out to top-level expense categories and to "Saved".
- If spending is above income, a "From savings" source makes up the difference and "Saved" is not shown.
- Built in the browser from the profit and loss response at depth 1. It needs no endpoint of its own.

### 8.8 Calendar

The existing `/reports/calendar` endpoint stays and moves onto the engine, which fixes its sign
and visibility defects. It is still not shown on screen in this project.

## 9. The filter bar

Shown above every report. Choices persist while switching reports and are remembered per
organization in the browser.

| Filter | Choices | Notes |
|---|---|---|
| Period | This month, Last month, This quarter, Last quarter, This financial year, Last financial year, This calendar year, Last 12 months, All time, Custom dates | As-of reports use the period's end date |
| Compare with | None, Previous period, Same period last year | Adds a comparison column, a change column and a change % column. Not available in the views named in 7.3 |
| Columns | Total only, By month, By quarter, By year, By project | Always ends with a Total column. Not available together with Compare, or in the views named in 7.3. At most 24 columns; a wider choice asks the user to narrow the period |
| Projects | All, or any selection | Clamped to the caller's access |
| Currency view | As entered, Project currency, My currency (default), Another currency | See 7.3. "My currency" shows the member's saved currency with a link to change it. "Another currency" offers the whole currency catalog |
| Depth | 1, 2, 3, All | |
| Show zero rows | Off (default), On | |
| Primary amounts only | Off (default), On | Shown only to callers who see full amounts everywhere |

- **Quarters** follow the financial year.
- **Financial year start month** is a household setting (section 11), January unless changed. Owners and admins can change it from the Reports screen. Until it has been set once, the Reports screen shows a one-line prompt asking them to confirm it.
- For as-of reports, "By month", "By quarter" and "By year" give one column per period end. "By project" gives one column per project.
- "Previous period" means the period of the same length ending the day before this one starts. For a full calendar month, quarter or year it means the previous full month, quarter or year.

## 10. Drill-down, export and charts

### 10.1 Drill-down

The existing account ledger cannot reproduce a report figure: it does not convert currencies,
has no primary-only switch and cannot limit itself to cash transactions. Drill-down therefore
gets its own endpoint and view, built on the engine.

- **Entries behind a figure.** A new report endpoint returns the counted lines behind one figure. It takes the same filters as the report (projects, reporting currency, primary amounts only) plus:
  - an account (with or without its descendants), or an account type (income or expense) for rows that span accounts;
  - a date range, or an as-of date;
  - the rate basis the figure used (movement or closing);
  - optionally a payee (a payee, a free-text counterparty, or "no payee"), and "cash transactions only" for cash flow rows.
- **What it returns.** Each line with date, project, description, payee, account, the other accounts, the original currency and amount, and the converted amount. Then a subtotal per original currency and a converted total. The converted total equals the figure clicked. It is paged, and the totals cover the whole range, not the page.
- **The view.** A drill-down panel inside Reports, laid out like the ledger table. Clicking a line opens the existing transaction detail. A back arrow returns to the report with its filters and scroll position intact.
- **Which figures are links:**
  - Account rows, heading rows and section totals (Income, Expenses, Assets, Liabilities, each cash flow group): link to their entries.
  - "(posted directly to …)" rows: link to that account's entries without descendants.
  - Payee, project and month rows in the analysis screens: link to their entries.
  - The two surplus rows on the balance sheet: open profit and loss for that row's date range.
  - "Exchange difference" rows: open a small table with one row per currency: the balance in that currency, its value at movement rates, its value at the closing rate, and the difference.
  - Net, Savings rate, Net worth, Total equity, opening cash and closing cash are sums of rows shown above them and are not links.
- Chart marks (a bar, a point, a flow) drill down like the table figure they represent.

### 10.2 Export

- **CSV and Excel** for every table report, reflecting the current filters. Each file starts with a header block: organization, report name, period, currency, projects, generated date and time, and the restricted note when it applies.
- Text cells are escaped against spreadsheet formulas, reusing the rule the ledger CSV export already applies.
- In Excel, amounts are numbers, not text.
- **PDF:** a Print button with a print layout: header block, no navigation or filter bar, page breaks between sections.

### 10.3 Charts

- A chart library replaces the hand-drawn SVG. Recharts is recommended; the builder may choose another that supports React 19, line, bar and flow (Sankey) charts.
- Every chart has hover values, a legend where there is more than one series, and axis labels with the currency.
- Charts follow the `dataviz` skill's guidance at build time and stay readable for colour-blind users (never colour alone).
- Charts: net worth over time (8.5), income against expenses by month with a net line (on profit and loss when columns are By month), category bars and monthly trend (8.6), flow diagram (8.7).

## 11. Data changes

One migration, `0009`:

- `account.is_cash` boolean, default false. Set to true for each household's seeded `1100 Cash & Bank` account. New households get it from the seed. The account form shows a "Cash or bank account" checkbox on asset accounts; a sub-account under a cash account is cash without needing the box.
- `household.fiscal_year_start_month` small integer 1 to 12, empty until set; empty means January.
- `household.base_currency` may be empty: a new organisation has none until its owner picks one. Existing organisations keep theirs.
- `project.base_currency` becomes required. Existing projects without one get their household's base currency. A request without one gets the household's.
- `transaction.project_rate`: the stored rate from transaction currency to project currency, greater than zero, empty for drafts, same-currency entries and entries that predate this change.
- `household_member.report_currency`: the reader's currency, empty meaning the household base currency.
- The currency catalog is completed with every active ISO 4217 currency and its decimals. The seed carries the same list. Unknown currency codes are rejected everywhere they are entered.

No new tables. Row-level security is unchanged.

**Project currency cannot change once the project has posted entries.** The server refuses it,
because stored rates point at that currency.

## 12. Other changes this project includes

- **Choosing the organisation's currency.** A new organisation's owner is asked for it on first use. Until then, creating projects, posting and converted reports are refused with a message saying so. Household creation in `deps.py` stops assuming a currency. Sign-in is unchanged. The owner may change it only while the household has no posted entries.
- **Transaction entry form.** Gains a currency picker, pre-filled with the project's currency. No rate field.
- **Project form.** Picks the project's currency from the catalog.
- **Accounts with a fixed currency** accept only entries in that currency. A transfer between currencies is two entries through a currency transfer account that the user creates (a cash-or-bank account with no fixed currency). An account's currency cannot be set to one that conflicts with its posted entries.
- **Accounts tab balances.** An account whose posted lines are all in one currency shows its balance in that currency. A heading or account that mixes currencies shows the equivalent in the reader's currency at today's closing rate, marked "≈". If a rate is missing, it shows "mixed currencies".
- **Account ledger.** When its entries are in more than one currency it shows each line's currency and hides the running balance and totals.
- **Budgets** (the Budgets screen) are in their project's currency, and "spent" is converted into it. A budget with no project uses the organisation's currency. If a rate is missing, "spent" is not shown and the missing rate is named. Envelope Budget is unchanged and gets its own design later.
- **No hardcoded currencies or formats** anywhere in the frontend.
- **Exchange rates screen.** A list of rates by pair and "valid from" date, and a form to add one. Past dates are allowed. It opens from the Reports screen and from the missing-rate message.
  - Every member can view rates. Only owners and admins can add, change or delete them. A product admin acting as the organisation counts as an owner.
  - Saving a pair and date that already has a household rate replaces it.
  - A household rate can be deleted. Global rates are read-only; a household overrides one with its own rate.
  - Every add, change and delete is written to the audit log with the old and new value.
- **Old report endpoints.** `/reports/net-worth`, `/reports/cash-flow` and `/reports/spending` are replaced. Tests of report clamping and R23 move to the new shapes and keep asserting the same access rules.

## 13. Constraints

- **Sign-in is untouched.** Every endpoint uses the existing `require_household` dependency. No change to authYantra integration, token handling or the set of roles. The owner-and-admin check on exchange rates uses the role already in the token.
- **No country or currency is special.** No currency code, country, financial-year start, number format or date format is hardcoded in backend or frontend code, in defaults, or in migrations. Currencies come from the catalog. Numbers and dates are formatted for the reader's browser locale, with each currency's own number of decimals. Test data may use any currencies but no behaviour may depend on which.
- Money is `Decimal` in the backend and a string in JSON, as today. Rounding happens only for display, using the displayed currency's `decimals`.
- The engine reuses `visible_amount`, `view_conditions`, `BalanceView`, `rollup`, `descendant_ids` and `resolve_rate` rather than copying them.
- Existing conventions hold: migrations through Alembic, integration tests under `backend/tests/integration`, pure-logic unit tests for the engine, Vitest for frontend helpers.
- Before rollout, the owner's production data gets a pre-flight check (section 16, check 12).

## 14. Exact definitions

"Target currency" is the currency a figure is shown in. In "As entered" nothing is converted.

- **Movement value of a line:** its signed amount, converted as in 7.3 "Movement value".
- **Movement-value balance of an account as of date D:** the sum of the movement values of every counted line dated on or before D.
- **Closing-value balance of an account as of date D:** group the counted lines dated on or before D by transaction currency, sum the signed amounts in each currency, convert each sum to the target currency by the rates table on D, and add the results.
- **Period movement of an account:** the sum of the movement values of counted lines dated within the period.
- **Trial balance columns:** an account's movement-value balance goes in the column of its normal side when positive, and in the opposite column, as a positive number, when negative.
- **Cash movement of a non-cash line:** for a debit line, a cash outflow of its amount; for a credit line, a cash inflow of its amount, at movement value.
- **Financial year containing date D:** starts on the first day of the household's start month on or before D.
- **All time:** from the first entry up to today.

Where sections 8.1 to 8.5 say "movement rates" or "closing rate", they mean movement value and
closing value as defined here.

## 15. What the builder decides

- Module layout, endpoint paths and response shapes, provided each response carries: reporting currency, the `restricted` flag, the list of missing rates, the column definitions, and for every figure enough to drill down (account and date range).
- SQL grouping strategy and any indexes, guided by section 7.7.
- The chart library and Excel library.
- Component structure, and how filter state is held and remembered.
- Whether the Accounts tab change ships with the engine or as a follow-up commit.
- Exact wording of labels, warnings and empty states.

## 16. Acceptance checks

Each is an automated test unless marked manual.

1. A refund (credit to an expense account) reduces spending, profit and loss expenses and calendar expense for that day.
2. With entries in three currencies across projects with different base currencies, and rates present, the trial balance columns are equal to within 0.01 in the reader's currency.
3. The balance sheet's total equity equals assets minus liabilities to within 0.01, and "Exchange difference" equals the formula in 8.3.
4. Profit and loss net for "All time" equals the balance sheet's two surplus rows added together.
5. Cash flow: opening cash plus movements plus exchange difference equals closing cash, and closing cash equals the balance sheet's cash accounts.
6. "By project" columns add up to the Total column on profit and loss and on the balance sheet.
7. With a needed rate missing (movement rate missing while a closing rate exists, and the reverse), the report shows no figures, is marked incomplete, names each missing pair and the date needed, and shows no "Balanced" tick. After the rate is added it shows every currency. "As entered" works throughout.
8. A member without shadow visibility gets totals built from primary amounts only, in every report they can open and in every export. An owner with "primary amounts only" on gets the same figures.
9. Access: a restricted member gets 403 on trial balance, balance sheet, cash flow statement and net worth; gets clamped figures on the others; and gets an empty report when asking only for a project they lack.
10. Net worth over a 365-day range issues a fixed number of queries, asserted in the test, not one per day.
11. Drill-down: for an account row, a mixed-currency heading, a cash flow row, a payee row and a balance sheet row at the closing rate, the drill-down's converted total equals the report figure. With "primary amounts only" on, and for a restricted member, the drill-down shows primary amounts only.
12. Pre-flight on production data (manual): list lines posted directly to heading accounts and inactive accounts with a balance. Explain the `1110 Cash on Hand` figure of -7,101.00 against a visible child total of GHS 3,800.00 seen on 2026-11-29 before reports go live.
13. Exports: CSV and Excel for profit and loss and balance sheet open with the header block, numeric amounts, and escaped text.
14. Exchange rates: a viewer or editor cannot add, change or delete a rate; an owner can; saving the same pair and date twice replaces the rate; each change appears in the audit log.
15. An amount converts through the household base currency when no direct or inverse rate exists for the pair.
16. Currency views: "As entered" shows one column per transaction currency, no cross-currency total, and needs no rates. "Project currency" shows each project in its own currency, with a total only when the selected projects share a currency. "My currency" uses the member's saved currency, and two members with different saved currencies get different, correctly converted figures from the same data.
17. Stored rate: an entry in a currency other than its project's cannot be posted when the table has no rate. Once posted, its project-currency figure does not change when the table changes. A reversal cancels it exactly. An older entry without a stored rate uses the table.
18. A project's currency cannot be changed once it has posted entries.
19. Independence: a search of the backend and frontend source finds no hardcoded currency code or country outside tests and the currency catalog, and a new household with a base currency other than the owner's three behaves identically.
20. Existing backend and frontend test suites pass.
21. Rate lookup: the more recent of the direct and inverse pair wins; on the same date direct wins; household beats global.
22. Fixed-currency account: an entry in another currency is refused on create, edit, correct, import and opening balance.
23. A new organisation has no currency until its owner chooses one.
24. A budget is in its project's currency and its "spent" is converted into it.
25. The account ledger hides running balance and totals when currencies are mixed.

## 17. Clarifications from the builder check (all *my calls*)

1. **Drill-down is a new report-aware endpoint and view,** not the existing ledger, because the ledger cannot match a converted, primary-only or cash-only figure (10.1).
2. **Superseded by section 19:** a report with any missing rate shows no figures.
3. **Conversion may go through the base currency** when a direct pair is missing (7.3).
4. **Exchange rates are owner-and-admin only to change,** can be replaced and deleted, and are audited (section 12).

## 18. Owner's changes of 2026-11-29 (after the builder check)

The owner asked for these; they are his decisions, not the designer's:

1. The product is independent of country and currency. The owner's three countries are an example only.
2. Every project has a base currency.
3. The user maintains exchange rates, so reports can be read in transaction currency or project currency (made precise in section 19).
4. A user can read reports in the currency of their own country.

The earlier "rate on the transaction" proposal was replaced in section 19 by the rates table.

## 19. Stage 0 decisions (2026-11-29)

The owner answered these before planning. Sections 7.3, 11, 12, 14 and 16 are written to match.

1. Rates are maintained in one table with "valid from" dates, like SAP TCURR. The user enters only the transaction currency. No currency is ever dropped. (Owner.)
2. A posted entry keeps its converted amount. (Owner.)
3. A report needing a missing rate asks for it and shows no figures. (Owner.)
4. Budgets are in project currencies. The Budgets screen is fixed now; Envelope Budget gets its own design later. (Owner.)
5. Currency picker on the entry form; no default currency for a new organisation; fixed-currency accounts enforced; original amount when the target is the entry's currency; newer of direct and inverse rate wins; one column in charts of multi-column views; ledger hides totals when mixed; all hardcoded currencies removed; full ISO 4217 list; financial year empty until set; project currency defaults to the organisation's; "All time" ends today. (Proposed by the designer, accepted by the owner.)
6. The local `worthwise` database holds test data only. Automated tests use a separate disposable database. (Owner.)
7. The owner asked for the build to run unattended, stage by stage, without the approval stops.

## 20. Decisions made during the build (all *my calls*; the owner may overrule)

1. **Contra accounts** are signed by their account type's natural side, so for example accumulated depreciation reduces total assets. This differs from 7.2 only for accounts whose normal side is opposite to their type's.
2. **Net worth change** is measured from the day before the period, so the first day counts (8.5).
3. A product admin acting as an organisation reads its settings through the system connection, because row-level security hides that one row; they cannot change those settings.
4. The organisation's currency can be changed by its owner only while no entry is posted.
5. A currency transfer account is not seeded; the user creates it as a cash-or-bank account with no fixed currency.
6. Existing budgets keep their stored currency; new ones take the project's.
7. The ledger CSV gains a Currency column only when the ledger mixes currencies.
8. Spending analysis grouped by month has no comparison column.
9. Calendar needs a single currency and is refused in views without one.
10. "This ..." periods run up to today.
11. In the money-flow diagram a category with a negative total moves to the other side, so "Saved" equals income less spending.
12. Exports are generated on the server (openpyxl); charts use Recharts.

