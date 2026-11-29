# WorthWise Reports Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Replace the three basic charts with correct, multi-currency financial statements with filters, drill-down and export.

**Architecture:** One reporting package (`app/services/reporting/`) loads grouped ledger rows once and does all conversion and arithmetic in pure functions; every endpoint, export and drill-down is a view of it. Exchange rates come from one table with "valid from" dates; posted entries store their converted rate. The React app renders what the engine returns and computes no totals.

**Tech Stack:** FastAPI, SQLAlchemy 2 async, Alembic, Postgres 16/17, openpyxl (Excel), React 19, TanStack Query, Recharts (charts), Vitest.

**Spec:** `docs/superpowers/specs/2026-11-29-worthwise-reports-design.md` (sections 7-16 and 19).

**Execution:** native, unattended (owner asked: no stops). Branch `feat/reports-rebuild`.

## Global Constraints

- Never commit to `main`, never push, never deploy, never touch a production database.
- Tests run against the disposable container `ww-pg` only: `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise`. Never point tests at the `worthwise` database on port 5432 (the fixture drops `public`).
- Report code never reads `TransactionLine.amount` directly: always `visible_amount(view)`.
- No full (shadow) amount in any response, export or error for a restricted caller.
- No hardcoded currency code, country, financial-year start, or number/date format in `backend/app` or `frontend/src` outside the catalog (`app/db/seed.py`) and tests.
- Money: `Decimal` in Python, string in JSON; round only for display.
- Migrations 0001-0008 untouched. 0009 must upgrade, downgrade and upgrade again.
- No existing assertion weakened or removed. Setup-only changes are allowed where a new organisation no longer has a currency; `test_member_access.py` report tests change shape only.
- New dependencies: only `openpyxl==3.1.5` (backend) and `recharts@^3.11` (frontend). `python-multipart` etc. already present.
- Sign-in, token handling and roles unchanged.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

Commands: backend `cd backend && WW_TEST_DATABASE_URL=... ./.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`; frontend `cd frontend && npm test && npm run build`.
Baseline: backend 236 passed, frontend 53 passed.

Per task: write the named tests, run them and see them fail, implement, run the full suite, commit.

## Review Focus

1. A report where one needed rate is missing deep in history: no partial figure anywhere (JSON, export, drill-down). Test in Task 4.
2. A restricted member exporting or drilling down: primary amounts only. Tests in Tasks 6 and 8.
3. A reversal or correction of a foreign-currency entry after the rate table changed: reversal nets to zero. Test in Task 2.
4. A household still without a currency: clear refusal, never a 500. Test in Task 2.
5. A global exchange rate cannot be changed or deleted by a household (RLS lets the write through; the app must refuse). Test in Task 7.

---

## Task 1: Migration 0009, models, currency catalog

**Files:** Create `backend/migrations/versions/0009_reports.py`; modify `app/models/{account,household,project,transaction}.py`, `app/db/seed.py`, `app/services/provisioning.py` (seed sets `is_cash` on 1100); test `tests/integration/test_migrations.py` (add), `tests/test_currency_catalog.py`.

**Interfaces (Produces):** `Account.is_cash: bool`; `Household.base_currency: str | None`; `Household.fiscal_year_start_month: int | None`; `HouseholdMember.report_currency: str | None`; `Project.base_currency: str` (NOT NULL); `Transaction.project_rate: Decimal | None` = `Numeric(30,16)`; `CURRENCY_SEED` = full ISO 4217 `(code, name, symbol, decimals)`; `CASH_CODE = "1100"`.

- [ ] Tests: `test_catalog_has_active_iso_codes` (GHS decimals 2, JPY 0, KWD 3, CLF 4, codes unique, 3 upper letters); `test_0009_up_down_up` (project without currency gets household's; 1100 gets `is_cash`; GHS present; downgrade then upgrade succeeds, run as in the existing migration tests, including a non-superuser owner under FORCE RLS if that file has such a helper).
- [ ] Migration: follow 0008's `_lift_force`/`_restore_force` for data updates; `down_revision = "0008_opening_entries"`; embed the catalog list in the migration (insert missing, `ON CONFLICT DO NOTHING`); CHECKs for month 1-12 and `project_rate > 0`. Downgrade: restore NOT NULL on household currency after filling empties from the household's first project, raise if none; leave catalog rows.
- [ ] Commit `feat(db): 0009 reports schema and ISO currency catalog`.

## Task 2: Currencies, rate lookup, organisation currency, stored rate, forms

**Files:** Create `app/services/rates.py`, `app/services/currencies.py`; modify `app/services/fx.py`, `app/api/deps.py` (pass `base_currency=None`), `app/services/provisioning.py`, `app/api/v1/{households,projects,transactions,imports,accounts,me,budgets,instruments}.py`, `app/services/opening.py`, `app/services/txn_lifecycle.py`, schemas; tests `tests/test_rates.py`, `tests/integration/test_currency_rules.py`.

**Interfaces (Produces):**
```python
# app/services/rates.py  (pure + loader)
@dataclass(frozen=True)
class RateRow: base: str; quote: str; rate: Decimal; as_of: date; household: bool
class RateBook:
    def __init__(self, rows: Iterable[RateRow], bridge: str | None): ...
    def lookup(self, base: str, quote: str, on: date) -> Decimal | None   # 1 when base == quote
async def load_rate_book(db, household_id) -> RateBook                    # one query; bridge = household base
# app/services/currencies.py
async def assert_known_currency(db, code: str) -> str                    # upper-cased; 422 "unknown currency 'XXX'"
async def household_currency(db, household_id) -> str                    # 409 "choose the organisation's currency first"
# app/services/txn_lifecycle.py
async def stamp_project_rate(ctx, txn, *, book: RateBook | None = None) -> None
    # sets txn.project_rate; None when currencies equal; 422 "no exchange rate for A to B on D"
async def assert_account_currencies(ctx, lines, currency: str) -> None    # 422 naming the account
```
`fx.resolve_rate`/`convert` keep their signatures and delegate to `RateBook`.

Endpoints: `GET /households/current/settings` → `{base_currency, fiscal_year_start_month}`; `PUT /households/current/base-currency {base_currency}` (owner or acting-as; 409 once posted entries exist and a currency is already set); `PUT /households/current/fiscal-year {month}` (owner/admin/acting-as); `PUT /me/report-currency {currency|null}`; `/me` includes `report_currency`.

Rules: stamp on create-posted, post, correct, import, opening; reverse copies `orig.project_rate`, or looks up on `orig.date` when the original is foreign without one. Draft edits clear it. Opening currency = `account.currency or project.base_currency`. Account currency check on create, edit, post, correct, import, opening (not reverse); account PATCH refuses a currency conflicting with posted lines. Project create defaults to household currency; PATCH currency refused when the project has posted entries.

- [ ] Unit tests: `test_newer_of_direct_and_inverse_wins`, `test_same_date_direct_wins`, `test_household_beats_global`, `test_bridges_through_base`, `test_none_before_first_valid_from`.
- [ ] Integration tests: `test_new_org_has_no_currency_until_chosen` (project create → 409 message; after PUT → 201); `test_unknown_currency_rejected`; `test_foreign_post_without_rate_refused` (422 names pair and date; draft allowed); `test_project_rate_stored_and_kept` (change table → stored value unchanged); `test_reversal_copies_rate`; `test_reversal_of_legacy_foreign_entry_uses_original_date`; `test_fixed_currency_account_refuses_other_currency` (create, edit, correct, import, opening); `test_project_currency_frozen_after_posting`.
- [ ] Test setup: add `await set_org_currency(client, headers, "INR")` helper in `tests/integration/helpers.py` and call it in the existing `_setup` functions; `test_context_from_token.py` assertion on the new household's currency becomes `is None` (approved change).
- [ ] Frontend: currency picker (`components/CurrencySelect.tsx`) in `TransactionForm`, `Projects`; `components/OrgCurrencyGate.tsx` shown to the owner when `base_currency` is null; `emptyForm(project_id, currency)` with no default; remove every `'INR'` in `Budgets`, `Instruments`, `Import`, `Projects`, `Accounts`, `txnForm`. Vitest: `toBody` sends the picked currency.
- [ ] Commits: `feat(fx): rate lookup by valid-from`, `feat(currency): organisation and project currency, stored rates, fixed-currency accounts`, `feat(ui): currency pickers, no hardcoded currencies`.

## Task 3: Reporting engine (pure)

**Files:** Create `app/services/reporting/{__init__,values,tree,columns,query}.py`; tests `tests/test_reporting_values.py`, `test_reporting_tree.py`, `test_reporting_columns.py`.

**Interfaces (Produces):**
```python
# values.py
@dataclass(frozen=True)
class LedgerRow:               # grouped, signed on the account's normal side
    account_id: UUID; project_id: UUID; currency: str; project_currency: str
    date: date; project_rate: Decimal | None; amount: Decimal; payee_key: str | None = None
class Converter:
    def __init__(self, book: RateBook, target: str | None, mode: Literal["entered","project","convert"])
    def movement(self, row: LedgerRow) -> Decimal | None    # None + records missing
    def closing(self, amount: Decimal, currency: str, on: date) -> Decimal | None
    missing: dict[tuple[str,str], date]                     # earliest date needed per pair
# tree.py
@dataclass
class TreeRow: key: str; account_id: UUID | None; label: str; depth: int; kind: str; values: list[Decimal]
def build_tree(accounts, own: dict[UUID, list[Decimal]], *, depth: int | None, show_zero: bool) -> list[TreeRow]
    # "account" rows, plus "direct" rows "(posted directly to X)" under headings with own figures
# columns.py
@dataclass(frozen=True)
class Column: key: str; label: str; kind: str; date_from: date | None; date_to: date; currency: str | None; project_id: UUID | None
def fiscal_year_start(d: date, start_month: int) -> date
def previous_period(date_from: date, date_to: date) -> tuple[date, date]   # full month/quarter/year aware
def same_period_last_year(date_from, date_to) -> tuple[date, date]
def period_slices(date_from, date_to, by: Literal["month","quarter","year"], fiscal_start: int) -> list[tuple[str,date,date]]
def net_worth_points(date_from, date_to) -> list[date]     # daily <=92 days, weekly <=2 years, else monthly; ends on date_to
```
Movement value (spec 7.3): target == txn currency → amount; else amount × (project_rate or book(txn→project)); then × book(project→target) when target != project. Zero amounts need no rate.

- [ ] Tests: refund negative for expense; original amount when target is entry currency; stored rate beats table; legacy uses table; missing records earliest date and returns None; zero needs no rate; tree roll-up, depth collapse, posted-directly row, zero rows hidden/shown; previous_period of a full month/quarter/leap February; fiscal slices starting April and January; point spacing at 92/93 days and 2 years.
- [ ] `query.py`: `async def ledger_rows(db, *, household_id, view, project_ids, date_from, date_to, by_payee=False, account_types=None, cash_account_ids=None) -> list[LedgerRow]` — one grouped query (account, project, currency, project currency, date, project_rate[, payee key]) over posted, non-deleted lines with `view_conditions`; `cash_account_ids` restricts to transactions having a line on one of them. Covered by Task 4 integration tests.
- [ ] Commit `feat(reports): pure reporting engine`.

## Task 4: Statement endpoints

**Files:** Create `app/services/reporting/{context,statements}.py`, rewrite `app/api/v1/reports.py`, `app/schemas/report.py`; tests `tests/integration/test_statements.py`, update report tests in `test_member_access.py`.

**Interfaces (Produces):** common query params `date_from?` (empty = all time), `date_to`, `project_ids[]`, `currency_view=entered|project|mine|other`, `currency?`, `compare=none|previous|year`, `columns=total|month|quarter|year|project`, `depth?`, `show_zero`, `primary_only`.
```python
class DrillRef(BaseModel): column: str; account_id: UUID|None; include_descendants: bool; account_type: str|None
    date_from: date|None; date_to: date; basis: str  # movement|closing
    cash_only: bool = False; payee_key: str|None = None
class ReportRow(BaseModel): key: str; label: str; kind: str; depth: int; section: str
    values: list[Decimal|None]; drill: list[DrillRef|None]
class ReportResponse(BaseModel): report: str; currency: str|None; currency_view: str; restricted: bool
    complete: bool; missing_rates: list[MissingRate]; columns: list[Column]; rows: list[ReportRow]; balanced: bool|None
```
Row kinds: `account`, `direct`, `total`, `computed`, `surplus`, `fx_diff`. Sections: `income`, `expense`, `asset`, `liability`, `equity`, `net`, `cash_opening`, cash-flow group names. `complete=False` ⇒ `rows=[]`, `balanced=None`. `columns=total` gives one column; month/quarter/year/project add a final `total`. >24 columns → 422 "narrow the period".
Endpoints: `GET /reports/trial-balance | profit-loss | balance-sheet | cash-flow-statement`. Balance reports 403 for members without all-project access: detail "{name} requires access to all projects". Primary only: `BalanceView(view.project_ids, frozenset())` when the caller sees full amounts everywhere; `restricted` true whenever any included project is primary-only.
Rows required: trial balance two value columns Debit/Credit per period column, plus `total`; profit-loss income tree, income total, expense tree, expense total, `net`, `savings_rate`; balance sheet per spec 8.3 including both surplus rows and `fx_diff`; cash flow per spec 8.4.

- [ ] Tests (acceptance 1-9, 16): refund; trial balance equal with three currencies and two project currencies; balance sheet equity = net worth and fx diff formula; all-time net = both surplus rows; cash flow opening + movements + fx diff = closing = balance sheet cash; by-project columns sum to total; missing rate → no rows, pairs listed, "entered" still works, rows after adding the rate; restricted totals = primary and `primary_only` equals them; 403s and clamping; entered/project/mine views and two members with different report currencies.
- [ ] Commit `feat(reports): trial balance, income statement, balance sheet, cash flow`.

## Task 5: Net worth, analysis, calendar

**Files:** extend `statements.py`, `reports.py`; tests `tests/integration/test_analysis.py`.

Endpoints: `GET /reports/net-worth` → `{...meta, points:[{date, assets, liabilities, net_worth}] per column, groups: ReportRow[] (second-level asset/liability, start & end & change)}`; `GET /reports/analysis?kind=expense|income&group_by=category|payee|project|month` → ReportResponse plus `share` per row and `monthly: [{month, amount}]`; `GET /reports/calendar?month=` unchanged shape plus meta, on the engine. Payee key: `p:<payee_id>`, `c:<counterparty>`, `none`. Delete `/reports/cash-flow` and `/reports/spending`.

- [ ] Tests: net worth 365 days issues the same query count as 30 days (SQLAlchemy `before_cursor_execute` counter); analysis by payee/project/month totals equal profit-loss total; calendar refund; speed smoke over 50,000 lines recorded, not asserted.
- [ ] Commit `feat(reports): net worth, spending and income analysis, calendar`.

## Task 6: Drill-down

**Files:** `app/services/reporting/drilldown.py`; tests `tests/integration/test_drilldown.py`.

Endpoints: `GET /reports/entries` (report params + DrillRef fields + `column`, `limit<=500`, `offset`) → `{complete, missing_rates, restricted, entries:[{transaction_id,date,project_id,project_name,description,payee,account_id,account_name,other_accounts,currency,amount,converted}], subtotals:[{currency,amount}], total, total_entries}`; `GET /reports/exchange-difference` → `[{currency, balance, at_movement, at_closing, difference}]`. For `basis=closing` each line converts at the closing date, and the total is converted per currency sum.

- [ ] Tests (acceptance 11): total equals report figure for an account row, mixed-currency heading, cash flow row (`cash_only`), payee row, balance sheet closing row, "entered" column; restricted and primary-only show primary; project-restricted member gets 403 on closing basis.
- [ ] Commit `feat(reports): drill-down entries and exchange difference detail`.

## Task 7: Exchange-rate rules, budgets, ledger

**Files:** `app/api/v1/fx.py`, `app/services/budgets.py`, `app/api/v1/budgets.py`, `app/services/ledger_view.py`, `app/api/v1/accounts.py`, schemas; tests `tests/integration/test_exchange_rates.py`, `test_budget_currency.py`, `test_ledger_mixed.py`.

- `POST /exchange-rates` owner/admin/acting-as; upsert on (household, base, quote, as_of); codes known, base != quote. `DELETE /exchange-rates/{id}` only `household_id == ctx.household_id` (404 otherwise). Audit actions `fx_rate.create|update|delete` via `record_household` with old and new. `GET` adds `is_global`, `limit/offset`.
- Budgets: `currency` optional on create and set from the project (else household); `spent: Decimal | None`, `missing_rates` listed; spent uses the engine's movement values.
- Ledger: `mixed_currencies: bool`; when true `opening_balance`, `closing_balance`, totals and per-line `balance` are null; every entry gains `currency`. CSV: Currency column, Balance empty when mixed. (Adding a CSV column changes `LEDGER_CSV_COLUMNS`; if an existing test pins the header, add the column at the end.)
- [ ] Tests: acceptance 14, 24, 25; global rate cannot be deleted or overwritten.
- [ ] Commit per bullet.

## Task 8: Export

**Files:** `app/services/reporting/export.py`; `reports.py` `format=csv|xlsx`; `requirements.txt`, `pyproject.toml`; tests `tests/integration/test_export.py`.

`def to_csv(report, header: list[tuple[str,str]], places: int) -> str`, `def to_xlsx(report, header, places) -> bytes`. Header block: organization, report, period, currency, projects, generated at (UTC ISO), restricted note. Text through the existing `_csv_text` rule (move it to `app/services/csv_safe.py`, import in both). Excel amounts are numbers.

- [ ] Tests (acceptance 13, 8): header block, numeric cells, `=HYPERLINK` account name escaped in both, restricted export shows primary, incomplete report exports no figures.
- [ ] Commit `feat(reports): CSV and Excel export`.

## Task 9: Frontend reports

**Files:** create `lib/periods.ts`, `lib/reportParams.ts`, `components/reports/{Reports,FilterBar,ReportTable,DrillDown,Charts,ExchangeRates,MissingRates}.tsx`; delete `components/Reports.tsx`; modify `lib/{api,money}.ts`, `App.tsx`, `index.css` (print). Install `recharts`. Load the `dataviz` skill before writing charts.

**Interfaces:** `periodRange(preset, today: Date, fiscalStartMonth: number): {from: string|null; to: string}`; `reportQuery(filters): Record<string, unknown>`; `formatMoney(value, currency, decimals?, locale?)` — decimals from the catalog (`/currencies`), locale from the browser.

- [ ] Vitest: every preset with fiscal start January and April; `reportQuery` drops compare/columns in `entered`; `formatMoney` existing expectations with explicit decimals and `'en-US'`.
- [ ] Build filter bar (persisted per org), tables with drill links, drill-down panel with back (keep filters and scroll), charts (net worth, income vs expense, category bars + monthly trend, Sankey from profit-loss depth 1), column picker for multi-column views, missing-rate and restricted banners, balanced tick, export and Print buttons, rates screen, fiscal-year prompt, report-currency chooser.
- [ ] `npm test && npm run build`; run the app locally and check each report in the browser if the browser tool is available, else say so.
- [ ] Commit `feat(ui): reports screen`, `feat(ui): exchange rates screen`.

## Task 10: Accounts tab, independence check, wrap-up

**Files:** `app/api/v1/accounts.py`, `app/schemas/account.py`, `components/{Accounts,Ledger,Budgets}.tsx`; `tests/test_independence.py`; this plan.

`AccountRead` gains `is_cash`, `balance_currency: str|None`, `balance_approx: bool`, `balance_mixed: bool` (`current_balance` null when mixed and unconvertible). Account form has the cash checkbox on asset accounts.

- [ ] Tests (acceptance 12 section on balances, 19): single-currency balance in that currency; mixed heading shows reader-currency "≈"; missing rate shows mixed. `test_no_hardcoded_currency_codes`: no quoted ISO code in `backend/app` (except `db/seed.py`) or `frontend/src` (except `__tests__`).
- [ ] Full backend, frontend, build. Fill the acceptance table. Commit.
- [ ] Final review of the whole branch diff by one fresh reviewer; fix real findings.

## Check 12: pre-flight query (the owner runs it; not run by the builder)

```sql
-- lines posted directly to heading accounts
SELECT a.code, a.name, t.currency, count(*) AS lines,
       sum(CASE WHEN l.direction::text = a.normal_balance::text THEN l.amount ELSE -l.amount END) AS net
FROM transaction_line l
JOIN "transaction" t ON t.id = l.transaction_id AND t.status = 'posted' AND t.deleted_at IS NULL
JOIN account a ON a.id = l.account_id
WHERE EXISTS (SELECT 1 FROM account c WHERE c.parent_account_id = a.id)
GROUP BY a.code, a.name, t.currency ORDER BY a.code;
-- inactive accounts with a balance: same select with  WHERE NOT a.is_active  and HAVING sum(...) <> 0
```
