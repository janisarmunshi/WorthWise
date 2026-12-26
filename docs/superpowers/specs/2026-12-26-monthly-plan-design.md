# Monthly plan, one Budget screen, cash flow and info buttons — design

Date: 2026-12-26. Product: CountPanda (repo wothWise). Status: draft for the owner's approval.

## Why

The owner records regular income and spending as transactions. They want to make provision for each
month from that regular pattern and see the month's cash flow three ways: projected, actual, and
projected vs actual.

Today:
- the Plan screen never reads budgets: it shows goals and a cash forecast built only from cash
  balances, recurring entries and loan instalments;
- a Budget is one spending cap per project per month, with no categories, no income, and no edit or
  delete. The owner's 7000 GHS for the Ghana project has no effect on Plan;
- the Envelope budget screen counts spending as a plus (available grows when you spend) and adds
  currencies together without converting;
- nothing compares projected with actual;
- the help guide promises "a limit for each category", which the app does not do.

The owner also wants every screen to explain itself: an (i) button per screen and on important
fields, with an example and a link to the relevant guide.

## Goals

1. A **monthly plan** per project: for each income and expense category, a projected amount, the
   actual amount from posted transactions, and the difference.
2. Projected amounts are **filled in by the app** and **adjusted by the person**:
   - from recurring entries where they exist;
   - otherwise from the average of the last 3 complete months;
   - a person's change wins over both and carries into later months until changed again.
3. Each month's plan is **saved once the month starts**, so past projections never change after the
   fact and projected vs actual stays honest.
4. A **whole-organization** view that is the **total of the projects**, converted into the
   organization's currency.
5. **One Budget screen** replaces both the flat Budget screen and the Envelope budget screen.
6. **Cash flow on Plan**: month by month, actual for past months, projected for coming months, both
   plus the difference for the current month.
7. **Info buttons**: one (i) per screen and one on each important field, giving what it is, how to
   use it and an example, with a "Read the guide" link where a guide exists.

## Non-goals

- Over-budget email or push alerts (still listed as planned on the site; stays planned).
- Envelope-style budgeting (give every unit a job, rollover, "To budget"). Removed, not rebuilt.
- A separate organization-level plan typed by hand (the owner chose the total of the projects).
- Changing how transactions, recurring entries, loans or reports work.

## Anti-goals (would make this a failure even if it works)

- A past month's projected figure that changes after the month ended.
- Plan totals that reveal amounts a member is not allowed to see (hidden split amounts).
- Website or guide text that promises something the code does not do (the owner's honesty rule).
- Forcing people to type every category before they get any value from the plan.

## Decisions the owner made

- Projected figures: the app fills them in and the person adjusts (not typed from scratch, not
  fully automatic).
- One Budget screen replaces the flat Budget and Envelope screens.
- Plans per project, plus a whole-organization view.
- The whole-organization view is the total of the projects (not a separate plan).
- Each month's plan is saved once the month starts (not worked out live every time).
- When a person changes a month's figure, the original projection is kept next to the new one.
- An (i) button for each screen and for important fields, with an example, linking to the guide.

## Approaches considered (how projections are kept)

- **Save each month's plan once it starts (chosen).** When a month begins, or when a plan for it is
  first read on or after its first day, the app fills each category's projected figure and saves it.
  Edits change the saved figure. Past months stay frozen. Months ahead are computed live with the
  same rules until they begin. Cost: a new table and a monthly fill step.
- Save only the person's changes and work everything else out live. Simpler, but last month's
  "projected" shifts whenever the 3-month average moves, so the comparison changes after the fact.
- Make every plan line a recurring entry. Reuses the forecast, but recurring entries post real
  transactions and cannot hold an average-based amount. Dropped.

## How it works

### Data the app already has (live database, 2026-12-26)
- 7 budgets in 2 organizations (they carry over); 0 envelope rows (nothing to carry over);
- 6 recurring entries in 2 organizations; 3 organizations, 8 projects.
- Every transaction belongs to a project; a category is an income or expense account.

### The monthly plan (per project)
- One row per income or expense category used by the project, in the **project's base currency**.
- Columns: Projected, Actual, Difference. Income and spending in separate groups, each with a
  total, then Net (income minus spending).
- **Actual** = posted, non-deleted transactions of that project in that calendar month, per
  category, converted to the project currency the way Budgets do today (line currency to project
  currency at the stored rate). Drafts never count.
- **Difference** = projected minus actual for spending (positive means under plan), actual minus
  projected for income (positive means more came in). Over plan is highlighted. The column header
  explains the sign with its (i).
- Categories with neither a projection nor actuals in that month are hidden; an "Add a category"
  control adds a row.

### How a projected figure is filled (per category, per month)
In this order, first match wins:
1. **The person's own figure**: the latest change made for this category in this month or an
   earlier month and marked to carry forward (see Editing).
2. **Recurring entries**: the sum, over the project's active recurring entries, of every occurrence
   due in that month (respecting frequency, interval, start/end dates and max count) of their lines
   on that category. An entry in another currency is converted at the latest rate on record; if no
   rate exists, or the entry's amount is variable, this step is skipped for that category.
3. **3-month average**: the average of the category's actuals over the 3 complete months before the
   plan month, counting a month with no activity as zero. Only months from the project's first
   entry count, so books that started recently average over the months they have.
4. Otherwise 0, shown as blank.

Each saved figure records where it came from (yours / recurring / average) and the screen shows a
small label, so the person knows which figures they have checked.

### Saving each month (freezing)
- A month's plan is saved on its first day by the daily worker that already runs recurring entries,
  and also on the first read of that month's plan if the worker has not yet saved it (whichever
  happens first; saving twice must not create duplicates).
- Once saved, the figures change only by a person's edit, never by recalculation.
- Months that ended before this feature shipped have no saved plan: they show Actual only, with
  Projected blank and a note saying planning started in the release month.
- Future months are computed live with the same rules and labelled "estimate until the month
  starts".

### Editing
- People who may manage budgets (owner and admin, the existing budget.manage permission) can edit
  the projected figure of the **current month and future months**. Months that have ended are read
  only.
- An edit applies to that month **and carries into later months** until changed again. A "This
  month only" choice applies it to that month alone.
- **The original stays (owner's decision):** the figure saved when the month started is kept as the
  month's *original* projection and never changes. A person's edit sets the *current* figure.
  Projected vs actual compares against the current figure; each edited row also shows the original
  and the difference against it ("Projected 2,600 (originally 2,100) · Actual 2,640 · Over 40").
  Totals show both: current planned total and original planned total. Future months have no
  original until they start; the original is whatever the month is saved with on its first day,
  including carried-forward figures.
- "Use suggestion" on a row clears the person's figure so the recurring or average value returns
  (for the current month it re-fills that row once; for future months they follow the live rules).

### Spending limit (the old flat budget)
- The existing per-project, per-month spending limit stays, shown above the category rows:
  "Spending limit 7,000 GHS · planned 6,400 · spent 5,120".
- It can now be edited and removed (today it cannot), and it carries into the next month when set
  with "carry forward" (default on for new limits; existing 7 budgets keep their months as stored).
- The dashboard ring and the over-budget warning use the limit when one is set, otherwise the
  planned spending total.
- An organization-wide limit (a budget with no project, which exists today) stays allowed and is
  shown on the whole-organization view.

### Whole-organization view
- Shows each project as a row group (collapsed by default, expandable to categories) and a grand
  total, all converted into the organization's currency with the reporting converter.
- A missing exchange rate shows the affected project with a "rate missing" note and leaves it out
  of the total, as Budgets do today.
- Read only: figures are edited inside each project.
- Needs organization-wide access (the same rule as the old envelope screen); members limited to some
  projects see only their projects and no organization total.

### Cash flow on Plan
- Replaces today's cash forecast table; goals stay on Plan.
- For the chosen scope (one project, or the whole organization), month by month: Starts with, Money
  in, Money out, Ends with.
  - Past months: actual (movement of cash and bank accounts, as Reports → Cash flow computes it).
  - Coming months: projected, from the plan: planned income in, planned spending out, plus
    scheduled loan instalments as their own line (as today).
  - Current month: projected, actual and difference side by side.
- Starts with for the first coming month = today's cash and bank balances, as the current forecast
  does; each later month starts with the previous month's ends with.
- Range: 3 past months and 3 to 12 coming months (selector kept).
- The screen states what is not predicted (e.g. spending on cards is counted when the plan counts
  it, not when the card is paid).

### Envelope screen removal
- Remove the Envelope tab, its API routes and its frontend code. Drop the `category_budget` table
  with a migration (0 rows live; the migration refuses to run if any rows exist, so no data is lost
  by surprise).
- Update the website and guides: "Category and envelope budgets" becomes a monthly plan by category;
  the budgets guide is rewritten to describe what the new screen does; a guide for "Plan and cash
  flow" is added.

### Info buttons
- One shared InfoButton component: an (i) next to a screen title or a field label. Click or tap opens
  a small panel; Escape, clicking outside or the close button closes it; keyboard focus moves into
  the panel and back; it reads well on a phone.
- Panel content: **What it is** (one or two sentences), **How to use it** (short steps), **Example**
  (with real-looking figures, e.g. GHS), and **Read the guide** when a guide covers it.
- "Read the guide" opens the guide inside the app (the same guide content the home page shows), not
  a new site.
- Content lives in one file so the wording can be reviewed in one place.
- Coverage:
  - **This release:** Budget screen (screen, Projected, Actual, Difference, source label, Spending
    limit, This month only, whole-organization view) and Plan screen (screen, cash flow, Starts with,
    Ends with, projected vs actual, goals).
  - **Same plan, final phase:** a screen-level (i) on every other tab, and field-level (i) on the
    fields the owner marks as important (proposed list in the plan: rates, project, split/hidden
    amounts, recurring frequency, loan schedule, opening balance, reconcile).

## Constraints

- Hidden amounts: actuals and averages shown to a person follow the same hidden-amount rules as
  Reports (use the reporting query path). Projections saved by the system are computed only from
  amounts everyone in the organization may see; a person's own figures are shown as entered.
- Currency: project plans in the project's base currency; organization view in the organization's
  currency; conversions through the existing reporting converter; a missing rate is shown, never
  guessed.
- Permissions: viewing a project's plan needs access to that project; editing needs budget.manage;
  the organization view needs organization-wide access.
- Honesty rule: every claim in the screens, (i) panels, guides and website must match working code.
- Look: the existing passbook light look and violet dark mode.
- Merge or deploy only when the owner asks.

## Calls I made after the builder check (owner can overturn)

- **Category key:** income and expense accounts can sit under headings (`parent_account_id`), but a plan
  row is always one account that takes entries; headings get no row of their own. A frozen row for an account later archived (`is_active` false) still shows, marked
  archived; it gets no new projections.
- **Carry-forward storage:** a person's carried figure is stored once as "from month X on" for that
  category; the monthly save reads it. "This month only" is stored on that month's row. (Schema
  detail stays with the builder; this is the behaviour.)
- **Hidden amounts:** system projections (recurring and average) use only amounts everyone in the
  organization may see. Actual, and every total and Net built from it, is computed per viewer from
  what that viewer may see, so no total reveals a hidden part by subtraction. A restricted viewer's
  Actual may then differ from an owner's for the same month; Projected is shared.
- **Spending limit:** stays in its stored currency (already forced to the project's currency). A
  limit marked carry forward is copied into the new month when that month is saved, so limits are
  frozen like the plan. With no limit, the dashboard ring uses the planned spending total, including
  a live estimate for months not yet saved.
- **Recurring entries:** a line with no amount counts as variable (skipped, falls back to the
  average); draft-mode entries count (they still mean expected money); only income and expense
  lines count; occurrences come from the schedule, never from what already posted; foreign currency
  uses the latest rate in the same rate book as the reporting converter.
- **Cash flow:** Money out is the plan's spending total (card spending counts when it is spent, not
  when the card is paid; the screen says so). Loan instalments add only their principal part as a
  separate line; the interest part is expected to be in the plan's interest category, so nothing is
  counted twice. For one project, cash means the cash and bank movement in that project's
  transactions (accounts can be shared between projects). The current month starts with the actual
  balance on its first day; projected ends with = starts with + planned in − planned out; actual ends
  with = today's balance.
- **Month boundaries:** organizations have no timezone setting, so months follow the same calendar
  date the recurring worker uses today (server date, UTC). "Complete months" for the average are the
  3 months before the plan month.
- **Release month:** the month in which this ships is saved on its first read, mid-month, from the
  same rules; months before it show Actual only.
- **Website:** the landing pages and guides live in the same frontend and ship with the app, so the
  copy changes deploy together with the screens.
- **In-app guide:** the guide content already sits in the frontend (`landing/guides.ts`); the app
  gets a small guide panel that opens a guide by id. No new site.
- **Organization view access:** only people with organization-wide access see it, and its total
  covers every project. Editing a project's plan needs budget.manage and access to that project.

## Left to the builder

- Table and column names, API shapes, and how the worker step is wired.
- Exact layout of the Budget and Plan screens within the existing look.
- Wording of the (i) panels, within the content rules above (the owner reviews it in one file).
- Test design, beyond: frozen months never change, carry-forward and "this month only", recurring
  occurrence counting, 3-month average edge cases, hidden amounts, currency conversion and missing
  rates, permissions, the envelope migration refusal.
