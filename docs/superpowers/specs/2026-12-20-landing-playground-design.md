# Landing page: a playground at the top, every feature below

Date: 2026-12-20. Status: proposed, waiting for the owner's approval.

## Why

The owner wants two things:

- The public page lists **every feature**: those that are built, and those that are planned but not built yet, shown as planned.
- The page **stops looking like a WordPress template**. It should feel live, with real controls to use, not stacked blocks of headings over three columns of text.

The owner chose a working copy of WorthWise that visitors try on the page (direction A in the mockups of 2026-12-20).

## What the owner decided

1. **Approach: a self-contained playground.** It runs only in the visitor's browser on sample figures. Nothing reaches the server and nothing is saved. A shared demo account and reusing the real app screens were both rejected.
2. **Layout: direction A.** The playground is the top of the page. Below it sits a board of every feature, which can be filtered by status.
3. **Release with primary and secondary.** The page goes live in the same release as the primary and secondary feature (spec `2026-12-20-equal-hidden-parts-design.md`), never before it. Until then, primary and secondary shows as "In progress".

## Goals and non-goals

**Goals:**
- A visitor understands within about ten seconds what makes WorthWise different, by using it:
  - one family's books across countries;
  - totals in any currency;
  - a private part that other people never see, while every column still adds up.
- Every planned feature is listed with an honest status.
- It works on a phone, with the keyboard, and with reduced motion.

**Non-goals:**
- A real demo login.
- Saving anything a visitor types.
- Pricing pages.
- New audience pages.

**Anti-goals** (failure even if it technically works):
- Any claim that something works when it doesn't.
- Any real figure or real person's data on the page.
- A page that sends what the visitor typed anywhere.

## Approaches considered

- **A (chosen): a self-contained playground.** It is safe, fast and can't break when the app changes. Its cost is that it copies the app's look, so it needs keeping in step by hand.
- **B: a shared demo account.** It is the real product, but it needs server work, misuse controls and wiping the data, and it puts strangers on the same server as family records. Rejected.
- **C: the real screens fed fake data.** It would match the app exactly, but those screens are tied into sign-in and the server, and are being changed right now. Rejected.

## The page, top to bottom

### 1. Top navigation

Families · Family business · Self-hosting · Features · Sign in · Create free account.

- "Features" replaces today's "How it works" link and scrolls down to the board (`#features`).
- Like today's link, it is hidden on narrow screens.

*(My call.)*

### 2. The playground: the top band, home page only

The headline and intro sit on the left. The sample books sit on the right, in a light panel on the dark band.

- **Sample family.** The sample in `components/landing/sample.json` (Accra savings, Dubai salary account, Pune flat and its loan) plus a salary that arrives in the Dubai account.
- **Controls:**
  - **Salary amount:** a number input, AED, default 100,000.
  - **Private part:** a slider from 0% to 60% in steps of 5, default 30%. It shows the Primary and Secondary amounts.
  - **Who's looking:** "You (owner)" or "Your brother" (no access to secondary amounts).
  - **Show totals in:** INR, AED, USD or GHS, using the sample's rough rates.
- **Output:**
  - A table of the four accounts with Primary | Secondary | Total columns and a Net worth row.
  - A net worth figure.
  - For "Your brother", Secondary is 0 everywhere and every column still adds up.
  - A short line under the controls explains what the viewer sees.
- **Status label.** A visible "Sample books. Nothing you type leaves this page." and a quiet "live" mark.
- **Calculation** lives in a pure module beside today's `sampleMath.ts`, so it can be unit-tested. *(My calls on the sample:)*
  - Only the salary carries a secondary part. Primary = salary − private part; Secondary = private part.
  - The salary lands in the Dubai salary account, so that row is 18,500 + salary, split into its two parts.
  - Every other row, the loan included, is all Primary with Secondary 0.
  - Each part is converted to the chosen currency and rounded to whole units. Total = the rounded Primary + the rounded Secondary, so every row and the net worth always add up across.
  - For "Your brother", Secondary is 0, so the net worth he sees is the Primary net worth. The figure visibly drops when you switch to him. That drop is the page's main message.

The Families, Family business and Self-hosting pages keep their own opening message (today's hero without the slideshow). *(My call: each of those pages already has its own message, and the playground's sample is a family across countries.)*

Today's four-message slideshow and the "I want to" cards (`QuickPick`) are removed from the home page. *(My calls on the existing pieces:)*

- **What goes:**
  - `QuickPick`;
  - the slideshow controls in `Hero`;
  - the `ww-guide` event;
  - the `FeatureGuide` section, whose text moves into the board's panel;
  - `ZeroCard`, which only the home slideshow used.
- **What stays:**
  - `Hero`, reduced to one message for the audience pages.
  - The visual cards those pages use: `CurrencyCard`, `AccessCard` and `ServerCard`.

The audience pages show everything below the playground: the strip, the board and section 5.

The page stays in its light colours even when the app's dark theme is on, as it does today. *(My call.)*

### 3. The strip

Four short facts in a row: 3 zeros · any currency · access per project · nominees.

### 4. The feature board: every page

- **Filters:** All / Built / In progress / Planned, each with its real count.
- **Grouping:** tiles are grouped by area, using the areas and features from the feature check of 2026-12-20 (list below).
- **Tiles.** Each tile has:
  - a title and one line;
  - a status label;
  - a "How it works" link that opens the feature's steps from today's `FeatureGuide` text in a panel. Only tiles that map to one of today's 12 guides get the link. No new guide text is written. *(My call: it keeps this a layout job, not a copywriting job.)* The import guide is corrected to name CSV, OFX and QIF.
- **Small working controls**, on about eight headline tiles. *(My call on which.)*
  - Loans: a prepay switch that shortens the term.
  - Nominees: a "90 days inactive" switch that shows the handover start.
  - Budgets: a slider that turns over budget.
  - Investments: a buy price against a current price, which gives the gain.
  - Statement import: CSV, OFX or QIF chips that show a parsed sample row.
  - Vault: a reveal button, with "reveal logged" appearing.
  - Reports: a "click a figure" that drills into entries.
  - Money lent: a reminder preview.
- **Planned tiles** look different from built ones: a dashed border and a "Planned" label. They have no controls and say nothing about dates.

### 5. Kept, tightened

These sections stay with the same text, restyled to the new look:

- Free for ever (the three promises and the contribute link)
- Prefer your own server
- Three steps to start
- Your books stay yours
- The footer

Today's "Also included…" paragraph goes, because the board covers it.

## The feature list for the board

The source is the feature check of 2026-12-20 (an agent read the roadmap, the specs and the code).

- **Built:** about 60 features across these areas:
  - ledger and entries
  - currencies
  - projects and sharing
  - banks and import
  - recurring, bills and loans
  - investments and assets
  - budgets and goals
  - reports
  - family protection
  - security and privacy
  - app experience
- **Decided against** (left off the page): tags, payroll and invoicing, automatic bank feeds, tax filing, native phone apps, scheduled reports, legal wills.

A feature that is built but switched off on the live server (WhatsApp reminders, the daily rate feed) is listed as Planned, because a visitor can't use it. A partly built feature is listed by what a visitor can use today.

### The itemised list (the source for `features.ts`)

Status: B built · W in progress · P planned. Lines are draft copy.

- **Ledger and entries:**
  - B Account codes and headings
  - B Void, correct or reverse an entry, with an audit trail
  - B Account ledger with a running balance
  - B Search and filter entries
  - B Payee, reference, notes and receipts on entries
  - B Duplicate an entry, saved templates, entry by keyboard
  - B Opening balances as dated entries
  - B Lock the books up to a date
  - B Transfers between your own accounts
  - W Primary and secondary amounts side by side
- **Currencies:**
  - B Any currency per account, dated rates, reports in any currency
  - B Unrealised gain or loss on foreign balances
  - P Exchange rates fetched daily
- **Projects and sharing:**
  - B Projects, alone or combined
  - B Roles per project, invites with access chosen first
  - B Custom roles; an accountant who can't touch cash
  - B Your own invite link
- **Banks and import:**
  - B Bank, card and wallet accounts with their details
  - B Statement import: CSV, OFX, QIF, with duplicates caught
  - B Rules that sort imported lines
  - B Reconcile against a statement
  - P Card due dates and minimum due
  - P Ready-made formats for Indian banks
- **Recurring, bills and loans:**
  - B Repeating entries, posted or drafted, skip one
  - B Subscriptions
  - B Bills calendar
  - B Loans with schedule, EMI split, prepayment
  - B Daily email of what is due
  - B Money lent, with proof
  - B Email reminders to a borrower
  - B A page for the borrower
  - P WhatsApp reminders to a borrower
- **Investments and assets:**
  - B Shares, funds, FDs, gold, property, vehicles; buy, sell, dividend, bonus, split
  - B Cost, gains, XIRR, allocation
  - B Benchmark comparison
  - B Short and long term capital gains
  - B Prices fetched or entered
  - B Documents on each asset
  - P Depreciation and value history
  - P Holdings per family member
- **Budgets, goals and forecasting:**
  - B Category and envelope budgets
  - B Goals tied to an account
  - B Cash-flow forecast
  - P Over-budget alerts
- **Reports:**
  - B Trial balance, balance sheet, income and expenses, cash flow
  - B Comparison periods, and click any figure for its entries
  - B Charts and a money-flow diagram
  - B CSV and Excel export
  - B Print or save as PDF from your browser
- **Family protection:**
  - B Nominees per project, with a waiting period
  - B Optional handover after inactivity
  - B Nominee requests that you can refuse
  - B Handover emails and a log
  - B Encrypted vault, every reveal logged
  - B Nominees see, never change
- **Security and privacy:**
  - B Private amounts hidden from totals and encrypted
  - B Access per project for accounts, budgets and vaults
  - B Activity log
  - B Export, backup and restore
  - B Delete your account
  - B Sign-in through authYantra with two-step sign-in
  - P Sign in with Apple
  - P Sign in with a mobile code
- **App experience:**
  - B Dashboard
  - B Guided first setup
  - B Works on your phone
  - B Dark mode
  - P Search across the whole app
  - P Help on every screen
  - P A notifications centre
  - P Date and number formats of your choice

The import tile names CSV, OFX and QIF, because the page undersold this before.

The list lives in one data file (`components/landing/features.ts`) with id, area, title, line, status and optional guide. Changing a status later means editing one line.

## Look

- **Kept from today:** colours (deep teal `#0E3B39`, brass `#E8C47C` / `#B07D22`, mint `#EEF4F0`) and fonts (Bricolage Grotesque for display, IBM Plex Sans for text).
- **What stops the template feel:**
  - The playground replaces a slideshow.
  - Tiles with controls replace columns of text.
  - Status filters replace a long list.
  - Fewer full-width sections, each with a job.
- **Motion:** only where the visitor acts, such as the net worth figure settling when it changes. Nothing moves on its own. With reduced motion, nothing animates.
- **Copy:** everything written for the visitor stays plain. Secondary amounts are described as "a private part only you and the people you choose can see". *(My call: it describes the owner's privacy rather than hiding things from a named relative. The "Your brother" viewer stays as the example of someone without access.)*

## Constraints

- No network calls from the playground or the board, and no tracking added.
- No new dependencies.
- It keeps today's search-result titles and descriptions per page (`audiences.ts`).
- Accessibility:
  - The controls are real buttons and inputs with labels.
  - The filter chips behave as a radio group.
  - The tile panel is a proper dialog, so focus moves into it and Escape closes it.
  - Visible keyboard focus on both backgrounds, as today.
- The figures are formatted per currency, with the Indian grouping for INR.

## Tests that must exist

- **Playground maths, unit tests:**
  - Primary + Secondary = Total for every row and for net worth.
  - "Your brother" gives Secondary 0 and Total = Primary.
  - Currency conversion matches `sampleMath.convert`.
  - The 0% and 60% ends of the slider.
- **The feature list:**
  - Every entry has a known status and area.
  - The counts the filters show equal the list.
  - No "decided against" item appears.
- `npx tsc -b --noEmit` and `npx vitest run` are green.
- The page is checked in the browser at phone and desktop widths. The dialog, focus and keyboard behaviour are checked there by hand; no component-test setup is added. *(My call.)*
- The existing `.landing-total` animation is reused for the net worth figure.

## Left to the builder

- The exact tile layout per breakpoint.
- How the playground stacks on a phone (controls above the table).
- Which icon goes on each area.

## Not in scope

- Translating the page.
- New audience pages.
- Analytics.
- A demo of the entry form itself.
