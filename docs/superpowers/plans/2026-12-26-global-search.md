# Global search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One search box in the app that finds entries, loans, money lent, recurring entries, deposits, accounts, payees and to-dos by name and rough amount, across every project the person can open, never showing what their screens hide.

**Architecture:** A pure query parser, one `GET /api/v1/search` endpoint whose per-kind finders reuse each list endpoint's own visibility helper, and a search panel in the app's top bar that opens results on their own screens through a shared "open this record" store.

**Tech Stack:** FastAPI, async SQLAlchemy, Postgres (RLS), pytest; React 19, TypeScript, zustand, @tanstack/react-query, vitest.

**Spec:** `docs/superpowers/specs/2026-12-26-global-search-design.md`

## Global Constraints

- Every visibility check reuses the existing helper named in the spec's table; no new visibility logic (recurring's check is moved into one shared function, not copied).
- Hidden amounts are matched only through `_amount_match` (`backend/app/api/v1/transactions.py:229`); never decrypt for someone who cannot see them.
- No result, count or `more` flag may reveal a record the caller cannot see on its own screen.
- Amount match: within ±10% of the typed number, in the record's own currency, no conversion.
- Up to 8 results per group; `more` is true only when a 9th visible record exists.
- Group order: transactions, loans, lendings, recurring, holdings, accounts, payees, todos.
- Query max 200 characters; minimum one word of 2+ characters or one amount, else empty groups.
- Amount-only transaction search considers at most the newest 5,000 candidate entries.
- Vault items are never searched.
- Nominee mode: to-dos and recurring come back as empty groups.
- Panel copy says search covers "entries, loans, money lent, recurring entries, deposits, accounts, payees and to-dos"; empty state example "Try a name and an amount, like Kofi 500".
- Debounce 300 ms. Open with `/` or `Ctrl+K`.

## Review Focus

1. A number typed with a currency sign or thousands commas (`₵1,200`, `$50`, `1,200.50`) must count as an amount; a European-style `1.200,50` must not be misread as 1.2 → Task 1 tests.
2. A query of `%`, `_` or `\` must match only those characters literally, never everything → Task 2 test.
3. Voided entries still appear (the Transactions list shows them) and are marked voided; deleted entries never appear → Task 2 test.
4. Results arriving out of order while typing fast must not replace newer results → Task 5 test (results keyed by query).
5. A project nominee sees only their nominated projects' records → Task 3 test.

---

### Task 1: Query parser

**Files:**
- Create: `backend/app/services/search_query.py`
- Test: `backend/tests/test_search_query.py`

**Interfaces:**
- Produces: `SearchQuery` (frozen dataclass: `words: list[str]`, `amount: Decimal | None`), `parse_query(q: str) -> SearchQuery`, `amount_bounds(amount: Decimal) -> tuple[Decimal, Decimal]` (0.9× and 1.1×), `SearchQuery.is_empty -> bool` (no 2+ char word and no amount).

- [ ] **Step 1: Write the failing tests**

```python
from decimal import Decimal
from app.services.search_query import parse_query, amount_bounds

def test_words_and_amount():
    q = parse_query("Kofi 500")
    assert q.words == ["kofi"] and q.amount == Decimal("500")

def test_currency_sign_and_commas_are_amounts():
    assert parse_query("₵1,200").amount == Decimal("1200")
    assert parse_query("$50 rent").amount == Decimal("50")
    assert parse_query("1,200.50").amount == Decimal("1200.50")
    assert parse_query("GHS300").amount == Decimal("300")

def test_european_decimal_is_a_word_not_an_amount():
    q = parse_query("1.200,50")
    assert q.amount is None and q.words == ["1.200,50"]

def test_second_number_becomes_a_word():
    q = parse_query("500 Kofi 2024")
    assert q.amount == Decimal("500") and q.words == ["kofi", "2024"]

def test_too_short_is_empty():
    assert parse_query("a").is_empty and parse_query("   ").is_empty
    assert not parse_query("ab").is_empty and not parse_query("5").is_empty

def test_bounds_are_ten_percent():
    assert amount_bounds(Decimal("500")) == (Decimal("450.0"), Decimal("550.0"))
```

- [ ] **Step 2: Run** `bash $S/t.sh -q tests/test_search_query.py` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement** in `search_query.py`. Number token regex: optional leading currency sign `[₵₦₹$£€]` or 3 letters, then `\d{1,3}(,\d{3})+(\.\d+)?|\d+(\.\d+)?`, whole token. Words lower-cased; input truncated to 200 chars.
- [ ] **Step 4: Run** the tests — Expected: PASS.
- [ ] **Step 5: Commit** `feat(search): query parser for words and rough amounts`.

### Task 2: Search endpoint with entries, loans, money lent, recurring, deposits

**Files:**
- Create: `backend/app/services/search.py`, `backend/app/schemas/search.py`, `backend/app/api/v1/search.py`
- Modify: `backend/app/api/v1/router.py` (include router), `backend/app/api/v1/recurring.py` (extract `recurring_visible`)
- Test: `backend/tests/integration/test_search.py`

**Interfaces:**
- Consumes: Task 1 `parse_query`, `amount_bounds`.
- Produces:
  - `recurring_visible(ctx: RequestContext, e: RecurringEntry) -> bool` in `api/v1/recurring.py` (`has_permission("transaction.create") and can_access_project(e.project_id)`), used by `list_recurring` and search.
  - Schemas: `SearchHit {kind: str, id: UUID, title: str, subtitle: str, project_name: str | None, date: date | None, amount: Decimal | None, currency: str | None, status: str | None}`; `SearchGroup {kind: str, hits: list[SearchHit], more: bool}`; `SearchResponse {groups: list[SearchGroup]}` — always all 8 kinds, in the Global Constraints order.
  - `async def search_all(ctx: RequestContext, q: SearchQuery) -> SearchResponse` in `services/search.py`.
  - `take_visible(rows: Iterable[T], visible: Callable[[T], bool], limit: int = 8) -> tuple[list[T], bool]` — stops at limit+1 visible; batches of candidates are fetched newest first until 9 visible or exhausted.
  - Route: `GET /api/v1/search?q=` with `require_household`, `q` max_length 200.
- Kinds in this task: `transactions` (reuse `_like_pattern`, the list's project filter, `_amount_match` with `amount_bounds`; amount-only limited to newest 5,000 candidates; amounts via `TransactionLineRead.from_line` masking — hit amount = largest visible line amount), `loans` (`loans._visible`; words: name, lender; amount: principal or emi), `lendings` (`lendings._visible`; words: person, notes; amount: any entry principal), `recurring` (`recurring_visible`; words: name, description, notes, payee name; amount: any `lines[].amount`), `holdings` (`holdings._visible`; words: name, symbol, deposit_ref, notes; amount: instalment or any trade amount). Words AND across the kind's fields. Accounts, payees, todos return empty groups until Task 3.

- [ ] **Step 1: Write failing integration tests** in `test_search.py` (use `tests/integration/helpers.py` patterns, see `test_txn_search_templates.py`):
  - `test_finds_entry_by_person_and_rough_amount`: entry "Paid Kofi" 520 → `q="kofi 500"` finds it; `q="kofi 700"` does not.
  - `test_words_must_all_match`: "Kofi rent" found by `kofi rent`, not by `kofi school`.
  - `test_groups_always_present_in_order`: response `kinds == ["transactions","loans","lendings","recurring","holdings","accounts","payees","todos"]`.
  - `test_eight_and_more`: 9 matching entries → 8 hits, `more` true; 8 → `more` false.
  - `test_member_without_project_finds_nothing`: editor with access to project A only; entry and loan in project B → empty groups, `more` false.
  - `test_hidden_part_never_matches`: split entry total 1000, primary 100, in a project where the viewer sees primary only → `q="1000"` finds nothing for the viewer, finds it for the owner; viewer's `q="100"` hit shows amount 100.
  - `test_literal_wildcards`: entries "100%_fun" and "Groceries" → `q="%"` and `q="_"` find only "100%_fun".
  - `test_voided_shown_deleted_hidden`: voided entry appears with `status == "voided"`; a deleted entry does not.
  - `test_loans_lendings_recurring_holdings`: one of each named after "Ama" with amounts near 300 → `q="ama 300"` returns one hit in each of those four groups.
  - `test_viewer_gets_no_recurring`: viewer (no `transaction.create`) → recurring group empty.
  - `test_empty_query_returns_empty_groups`: `q="a"` → every group empty.
- [ ] **Step 2: Run** `bash $S/t.sh -q tests/integration/test_search.py` — Expected: FAIL (404 route).
- [ ] **Step 3: Implement** schemas, `search_all`, the five finders, `take_visible`, route, router include; switch `list_recurring` to `recurring_visible`.
- [ ] **Step 4: Run** the new tests plus `tests/integration/test_recurring.py` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(search): search endpoint for entries, loans, money lent, recurring, deposits`.

### Task 3: Accounts, payees, to-dos and nominee mode

**Files:**
- Modify: `backend/app/services/search.py`
- Test: `backend/tests/integration/test_search.py`

**Interfaces:**
- Consumes: `hidden_account_ids`, `hidden_payee_ids` (`services/account_visibility.py`), `visible_folders` (`services/todo_access.py`), `ctx.shown_code`, `ctx.sees_all_projects`, `ctx.nominee`.
- Produces: finders for `accounts` (active only; words on name, and on code only when `sees_all_projects`; hit title = name, code shown via `shown_code`), `payees` (name), `todos` (title, notes, folder name; `visible_folders`; empty group when `ctx.nominee`). These kinds ignore the amount and return nothing when the query has no words. Recurring empty in nominee mode (already true via permission).

- [ ] **Step 1: Write failing tests:**
  - `test_name_only_kinds_ignore_amount`: payee "Kofi" and account "Kofi savings" → `q="kofi 500"` lists both; `q="500"` lists neither.
  - `test_hidden_payee_and_private_account_not_found`: payee and account used only in project B → member of A only finds neither by name.
  - `test_codes_hidden_from_limited_member`: limited member searching an account's code finds nothing and hits never carry a code; owner finds it by code.
  - `test_only_me_todo_private`: owner's Only-me to-do "Call Kofi" → another admin's `q="kofi"` has an empty todos group; owner finds it.
  - `test_nominee_view`: all-projects nominee (`X-Nominee-For`, see `test_nominees.py`) → transactions found, todos and recurring empty.
  - `test_project_nominee_limited`: project nominee for A → entry in B not found, entry in A found.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** the three finders and nominee handling.
- [ ] **Step 4: Run** `bash $S/t.sh -q tests/integration/test_search.py` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(search): accounts, payees, to-dos and nominee rules`.

### Task 4: Open a record on its screen

**Files:**
- Create: `frontend/src/lib/openRecord.ts`
- Modify: `frontend/src/components/Transactions.tsx`, `Loans.tsx`, `MoneyLent.tsx`, `Investments.tsx`, `Recurring.tsx`, `Todos.tsx`; (`wwApi.getTransaction(id)` already exists in `lib/api.ts:1160`)
- Test: `frontend/src/__tests__/openRecord.test.ts`, `frontend/src/__tests__/transactionsOpen.test.tsx`

**Interfaces:**
- Produces: zustand store `useOpenRecord` with `request: OpenRequest | null`, `open(req: OpenRequest): void` (sets request and calls `goToTab(tabFor(req))`), `take(kind): OpenRequest | null` (returns and clears a request of that kind). `type OpenRequest = {kind: 'transaction'|'loan'|'lending'|'recurring'|'holding'|'todo', id: string} | {kind: 'transactions-filter', q?: string, accountId?: string}`. `tabFor`: transaction/transactions-filter→`transactions`, loan→`loans`, lending→`loans` (MoneyLent renders inside the Loans tab, `Loans.tsx:137`), recurring→`recurring`, holding→`investments`, todo→`todos`.
- Transactions: on a `transaction` request clear project filter, search, dates, page, then select the id; if it is not in the loaded list, fetch it with `wwApi.getTransaction` and show `TransactionDetail`. On `transactions-filter`, set the search box and/or account filter.
- Other screens: on their request set their local open/editing id (clear their filters first).
- Keep `useTxnNav` working for its existing callers.

- [ ] **Step 1: Write failing tests:** store test — `open({kind:'loan',id:'x'})` sets request and calls `goToTab('loans')`; `take('loan')` returns it once then null. Transactions test — with a `transaction` request for an id not in the first page, the detail for that id renders (mock `getTransaction`).
- [ ] **Step 2: Run** `npx vitest run src/__tests__/openRecord.test.ts src/__tests__/transactionsOpen.test.tsx` (PowerShell) — Expected: FAIL.
- [ ] **Step 3: Implement** the store and the screen hooks.
- [ ] **Step 4: Run** the tests and `npx tsc -b --noEmit` — Expected: PASS, clean.
- [ ] **Step 5: Commit** `feat(search): open a record on its own screen`.

### Task 5: Search panel in the top bar

**Files:**
- Create: `frontend/src/components/search/SearchPanel.tsx`, `frontend/src/components/search/SearchButton.tsx`
- Modify: `frontend/src/App.tsx` (button before `QuickAddButton`, shown when `orgId`, including nominee view), `frontend/src/lib/api.ts` (`search(q: string): Promise<SearchResponse>`)
- Test: `frontend/src/__tests__/searchPanel.test.tsx`

**Interfaces:**
- Consumes: Task 4 `useOpenRecord`; backend `SearchResponse`.
- Produces: `SearchButton` (icon button, label "Search", opens panel; global `/` (not while typing in an input) and `Ctrl+K`), `SearchPanel` (input, 300 ms debounce, react-query key `['search', q]`, groups with headings "Entries", "Loans", "Money lent", "Recurring", "Deposits and investments", "Accounts", "Payees", "To-dos"; hidden when empty; up/down/Enter; Escape closes; full screen below `sm`). Clicking: entry/loan/lending/recurring/holding/todo → `open({kind,id})`; account → `open({kind:'transactions-filter', accountId})`; payee → `open({kind:'transactions-filter', q:name})`; "See all in Transactions" when the entries group has `more` → `transactions-filter` with the typed words. Copy from Global Constraints.

- [ ] **Step 1: Write failing tests:** renders empty-state copy; typing "kofi 500" calls `search` once after debounce and shows grouped hits; clicking an entry hit calls `open({kind:'transaction', id})`; `Ctrl+K` opens the panel; a slow response for "ko" arriving after the response for "kofi" does not replace the "kofi" results.
- [ ] **Step 2: Run** `npx vitest run src/__tests__/searchPanel.test.tsx` — Expected: FAIL.
- [ ] **Step 3: Implement** the panel, button and App wiring in the current app look (light Bamboo pop tokens, violet dark).
- [ ] **Step 4: Run** the tests, full vitest (`npx vitest run --maxWorkers=4`), `npx tsc -b --noEmit`, `npm run build` — Expected: all pass. Screenshot the panel light and dark at 1280 and 390 px with `appshot-cp.py` (update its auth route to `https://auth.marketyantra.com/**` and add a fake `/api/v1/search` answer).
- [ ] **Step 5: Commit** `feat(search): search panel in the top bar`.

### Task 6: Whole-branch verification

- [ ] **Step 1:** Backend full suite via `t.sh -q -n 8` — Expected: all pass (875 + new).
- [ ] **Step 2:** Frontend full vitest, tsc, build — Expected: pass.
- [ ] **Step 3:** Final whole-branch review (fresh reviewer, most capable model) with this plan's Review Focus; fix Critical/Important with tests; report to the owner. Merge, push and deploy only on their word.
