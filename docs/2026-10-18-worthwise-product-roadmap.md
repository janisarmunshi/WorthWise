# WorthWise product roadmap: from working core to professional application

Date: 2026-10-18. Owner: Janisar. Status: proposed, awaiting approval.

This roadmap turns WorthWise into a complete personal-finance and accounting product. It builds on
the original design (`WORTHWISE.MD`), keeps what makes WorthWise different, and adds the standard
features people expect from tools like Tally, Zoho Books, QuickBooks, YNAB, Actual Budget and
Monarch.

Each phase below is sized to ship on its own. Before building a phase, it gets its own short
design and an implementation plan, then goes through the same build-and-review process used for
the authYantra work.

## 1. What makes WorthWise different (keep these)

- **Projects:** isolated ledgers (Personal, Family, Business) with consolidated reporting across any selection.
- **Primary / shadow split:** on every transaction line, with the shadow part visible only to authorised members.
- **One shared chart of accounts,** so consolidation compares like with like.
- **Double-entry under the hood,** but with simple single-screen entry.
- **Multi-currency** with dated exchange rates.
- **Instruments:** loans, subscriptions, bank accounts, investments, assets, VPS, domains.
- **Encrypted vault** for credentials.
- **authYantra sign-in,** organizations and roles. WorthWise controls project and shadow access.

## 2. Where the product stands today

| Area | Today | Gap to professional |
|---|---|---|
| Chart of accounts | Tree of accounts, opening balance field, current balance | Manual codes; type picked by hand for sub-accounts; can post to heading accounts |
| Transactions | Double-entry lines, draft/posted, shadow split, projects | No void/correct/reverse in UI, no edit for drafts, no search/filter, no payee/reference/attachments in UI |
| Ledger | None | No account ledger, day book or trial balance |
| Reports | Net worth, cash flow, spending, calendar | No balance sheet, profit and loss, drill-down, period comparison or export |
| Banking | CSV import with rules | No reconciliation, no statement formats, no transfers shortcut, no credit card cycles |
| Recurring | None | No scheduled transactions, bills or reminders |
| Instruments | One generic table with JSON details | Not wired to the ledger; no loan schedules or investment holdings |
| Budgets | Envelope budget and period budgets | No goals, no forecast |
| Security | RLS, field redaction, audit of product-admin act-as | Vault not encrypted at rest; shadow amounts leak into report totals; accounts/budgets/instruments/vaults not project-scoped |
| UX | Tabs on one page | No dashboard, routing, mobile layout, dark mode, onboarding or settings |

## 3. Phases

Priority order is my recommendation. Phases 1 and 2 make the accounting trustworthy and are the
foundation for everything after them.

### Phase 1: Ledger you can trust (includes your three requests)

Goal: every entry can be found, checked and corrected the way an accountant expects.

1. **Automatic account codes.**
   - Picking a parent assigns the next free code under it, following the chart's pattern: children of 5000 step by 100 (5100, 5200), children of 5100 by 10 (5110, 5120), children of 5110 by 1 (5111).
   - A top-level account gets the next free hundred in its type's series: 1 assets, 2 liabilities, 3 equity, 4 income, 5 expenses.
   - A sub-account inherits type and debit/credit side from its parent.
   - A "change code" option stays for exceptions.
2. **Heading vs posting accounts.** Accounts with children become headings: they total their children and can't be posted to directly. Pickers show only posting accounts, with type-ahead search.
3. **Correcting transactions.**
   - **Void:** kept and struck through, excluded from balances.
   - **Correct:** voids the original and opens a pre-filled form.
   - **Reverse:** a mirror entry on a chosen date, for accountant-style corrections.
   - Drafts are editable.
   - Every change is recorded in an audit trail: who, when, what.
4. **Account ledger.**
   - Click any account to see its opening balance, then each posted entry with date, description, the other account, debit, credit and a running balance.
   - Date range filter and export to CSV and PDF.
   - Heading accounts show the combined ledger of their children.
5. **Transaction list.** Search, filters (date, account, payee, amount, status, project), paging, and a detail view with all lines.
6. **Richer entry form.**
   - Payee, reference number and notes.
   - Receipt attachments: image or PDF, stored privately.
   - "Duplicate last" and saved templates.
   - Keyboard-first entry, as the original design asks.
7. **Opening balances done properly.** Each opening balance becomes a dated opening entry against an "Opening Balance Equity" account, so the books balance from day one. This is the standard method; today it is only a number on the account.
8. **Lock date.** Owners can lock the books up to a date, after which entries can't be added, changed or voided. Reversals land after the lock date.

Done when: you can find any entry, see every account's ledger and running balance, and fix a
mistake without editing history.

### Phase 2: Financial statements and reports

Goal: the standard statements, consolidated across projects, in any reporting currency.

1. **Trial balance**, which must always balance.
2. **Balance sheet:** assets, liabilities and equity as of a date, with comparison to an earlier date.
3. **Profit and loss** (income statement) for a period, with comparison to the previous period or year.
4. **Cash flow statement:** money in and out by category, opening and closing cash.
5. **General ledger and day book** (all entries by date).
6. **Drill-down:** any number in any report opens the ledger entries behind it.
7. **Report options on every report:** project selection or consolidated, reporting currency, date range, primary-only or full view (if authorised), and accounts summarised to a chosen depth.
8. **Export:** PDF, Excel and CSV; print-friendly layout.
9. **Charts:** net worth over time, income vs expense by month, spending by category, top payees.

Done when: the balance sheet balances, profit and loss ties to the change in equity, and every
figure drills down to its entries.

### Phase 3: Banks, cards and cash

Goal: the day-to-day money accounts are accurate and quick to keep up to date.

1. **Bank, card and wallet accounts:** each linked to its ledger account, with bank name, masked account number, IFSC and type.
2. **Transfers:** one action that moves money between two of your accounts, such as a bank-to-cash withdrawal or a card bill payment.
3. **Statement import:** CSV, OFX and QIF, plus saved column mappings for common Indian bank formats (HDFC, ICICI, SBI, Axis). Duplicate detection. Rules auto-categorise as they do today.
4. **Reconciliation:**
   - Mark entries cleared and reconciled against a statement balance.
   - The difference shown until it is zero.
   - Reconciled entries locked.
5. **Credit cards:** statement date, due date, minimum due, and reminders.

Done when: a month of bank statements imports, categorises and reconciles to zero in minutes.

### Phase 4: Recurring items, subscriptions, bills and loans

Goal: nothing that repeats has to be typed twice, and nothing due is missed.

1. **Scheduled transactions** (daily, weekly, monthly, yearly or custom). Each can post automatically or wait for approval.
2. **Subscriptions:** plan, billing cycle, amount, next charge, and annualised cost. Linked to its schedule.
3. **Bills and renewals calendar:** subscriptions, domains, VPS, insurance and card dues in one view.
4. **Loans:**
   - Principal, rate, tenure and EMI.
   - An amortisation schedule.
   - Each EMI posted as principal plus interest.
   - Outstanding balance always current.
   - Prepayments recalculate the schedule.
5. **Reminders:** in-app and email reminders before due dates.

Done when: a loan's outstanding balance and the monthly subscription total update themselves.

### Phase 5: Investments and assets portfolio

Goal: one place for everything you own, valued and tracked over time.

1. **Holdings:** shares, mutual funds, fixed deposits, PPF/EPF/NPS, gold, crypto and bonds. Buy, sell, dividend, interest and bonus/split entries.
2. **Valuation:**
   - Prices entered by hand or from a price feed.
   - Market value, cost, unrealised and realised gain, and XIRR.
3. **Assets:** property, vehicles and valuables, with purchase value, current value, optional depreciation, and valuation history.
4. **Portfolio reports:**
   - Allocation by asset class.
   - Performance over time.
   - A capital gains summary (short and long term) to help with tax filing.
5. **Net worth** includes all holdings and assets automatically.

Done when: net worth shows banks, investments, assets and loans together, with history.

### Phase 6: Budgets, goals and forecasting

Goal: plan ahead, not just record the past.

1. **Budget vs actual for both budget styles**, with alerts when a category is over budget.
2. **Goals:** a target amount and date (emergency fund, car, travel), linked to an account. Progress tracked.
3. **Cash flow forecast:** expected balance for the next 3 to 12 months from schedules, loans and subscriptions.

### Phase 7: Multi-currency, complete

1. **Daily exchange-rate feed,** with manual rates able to override it.
2. **Foreign-currency accounts** with revaluation, showing unrealised exchange gain or loss.
3. **Every report available in any reporting currency** (with Phase 2).

### Phase 8: Security, privacy and collaboration

1. **Vault encrypted at rest:**
   - Revealing a secret requires a fresh sign-in check.
   - Every reveal is logged.
   - Deferred from the authYantra work as ruling R8.
2. **Shadow amounts:** stop them leaking into report totals for members who can't see them, and encrypt them at rest (ruling R8).
3. **Project-scoped access** for accounts, budgets, instruments and vaults, so restricted members only see their projects (ruling R22).
4. **Activity log:** a member-visible history of changes.
5. **Your data:** full export (JSON, CSV), backup and restore, and account deletion.

### Phase 9: Product experience

1. **App layout:**
   - A sidebar.
   - Proper page addresses, so pages can be bookmarked and the back button works.
   - Dark mode.
   - Mobile-friendly layouts.
2. **Dashboard:**
   - Net worth.
   - Cash on hand and bank balances.
   - This month's income vs spending.
   - Upcoming bills.
   - Budget status.
3. **Onboarding wizard for a new organization:**
   - Base currency.
   - Chart of accounts template (personal, family, small business).
   - First project.
   - Opening balances.
   - Invite members.
4. **Settings:** organization defaults, preferences (Enter acts as Tab, number format, date format), and notifications.
5. **Help:** the (i) help icons from the original design, and keyboard shortcuts.
6. **Global search:** across transactions, accounts, payees and instruments.

## 4. Recommended order

1. Phase 1: ledger you can trust.
2. Phase 2: financial statements.
3. Phase 9 items 1 to 3: layout, dashboard and onboarding. These make the product feel professional early.
4. Phase 3: banks, cards and cash.
5. Phase 4: recurring items, subscriptions, bills and loans.
6. Phase 8: security. Items 1 and 3 should land before inviting people outside your family.
7. Phase 5: investments and assets.
8. Phase 6: budgets, goals and forecasting.
9. Phase 7: complete multi-currency.

Phase 8 can move earlier if other people will use WorthWise soon.

## 5. Decisions needed from you

1. **Opening balances.** Convert to proper opening entries against Opening Balance Equity (recommended), or keep the simple field?
2. **Heading accounts.** Block posting to accounts that have children (recommended), or allow it?
3. **Lock date.** Owners only (recommended), or owners and admins?
4. **Market data.** Which price sources for Indian shares and mutual funds? A free source such as AMFI NAV files for mutual funds is the usual start.
5. **Email reminders.** Send through the same mail service authYantra uses?
6. **Order.** Confirm the order in section 4, or say what should come first.

## 6. Out of scope for now

- Automatic bank feeds or account aggregation. Statement import covers this first.
- Filing tax returns or GST compliance. Phase 5 provides a capital-gains summary only.
- Payroll and invoicing for businesses.
- Native mobile apps. The web app becomes mobile-friendly in Phase 9.
