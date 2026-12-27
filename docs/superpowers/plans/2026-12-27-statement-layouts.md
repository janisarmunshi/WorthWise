# Statement Layout Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** People teach CountPanda where a card statement's summary figures sit, keep that as a layout, and every PDF import preview checks the rows read against the statement's own totals; owners offer layouts, the platform admin shares them with everyone.

**Architecture:** The PDF reader keeps each line's pieces with x positions and returns the non-transaction lines that carry amounts. A pure service (`statement_layouts.py`) proposes anchors, finds figures and runs the checks. A new RLS table `statement_layout` holds layouts (own rows + shared rows with NULL household); admin actions go through the read-only system role, given INSERT/UPDATE on this one table only. The Import preview shows a Statement totals panel with a teach flow.

**Tech Stack:** FastAPI, async SQLAlchemy, Postgres FORCE RLS, Alembic; React + react-query; vitest; pytest (integration tests need `WW_TEST_DATABASE_URL`).

**Spec:** `docs/superpowers/specs/2026-12-27-statement-layouts-design.md`

## Global Constraints

- Nothing from a statement is stored except the label words a person saves; labels are lower-cased, digits and currency signs removed, at most 60 characters.
- A layout is saved only with a `total_due` anchor. Figure keys, exactly: `total_due`, `previous_balance`, `credits`, `charges`, `minimum_due`.
- Checks use tolerance 0.01 and every row read (before unticking or editing); they warn, never block.
- Other lines sent with a preview: at most 200; never stored.
- Statuses, exactly: `private`, `offered`, `shared`, `declined`, `withdrawn`.
- Suggestions: every label found; own layouts first, then most figures found; at most 3.
- Teach/edit/delete/offer need `account.manage`; picking a layout for an import needs import rights; support access is read-only (already enforced for non-GET).
- Privacy notice changes in the same release (frontend/src/legal/pages.tsx, date stays `2026-12-27` or later).
- Run tests: backend from `backend/` with `WW_TEST_DATABASE_URL="postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise" .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider <paths>`; frontend from PowerShell `npx vitest run <paths>`, then `npx tsc -b --noEmit`.

## Review Focus

1. A label word also printed in a transaction ("TOTAL GAS STATION … 500.00") — figures are matched only on lines that do not start with a date (test in Task 2).
2. Indian grouping and markers in summary figures ("1,23,456.00", "2,000.00 CR", "(450.00)") — parsed with the reader's own amount rule; CR/minus/brackets make the figure negative (Task 2).
3. A person typing a name or number into a label ("total due for 4315xxxx0003 janisar") — digits removed, length cut, stored cleaned (Task 2 and Task 4).
4. A card whose shared layout was withdrawn — preview shows "This layout was withdrawn; choose another", no checks, import still works (Task 4).
5. Another organisation guessing a private or offered layout id — 404 on read, pick and card assignment (Task 3/4).

---

### Task 1: The reader keeps piece positions and returns other lines

**Files:**
- Modify: `backend/app/services/import_pdf.py` (`_page_lines`, `read_lines`, `PdfStatement`, `read_statement`, `read_statement_isolated`)
- Modify: `backend/app/services/pdf_worker.py` (`answer`)
- Test: `backend/tests/test_import_pdf.py`, `backend/tests/integration/test_pdf_worker.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Piece: x0: float; x1: float; text: str`; `@dataclass(frozen=True) class PrintedLine: text: str; pieces: tuple[Piece, ...]`; `read_printed_lines(content: bytes, password: str | None = None) -> list[PrintedLine]` (`read_lines` stays and returns `[l.text for l in read_printed_lines(...)]`); `other_lines(lines: list[PrintedLine]) -> list[PrintedLine]` (lines that do not start with a date and contain an amount token matching `_AMOUNT`, first 200); `PdfStatement.other: list[PrintedLine]`; worker JSON key `"other": [{"text": str, "pieces": [[x0, x1, text], ...]}]`.

- [ ] **Step 1: Write failing tests**

```python
def test_other_lines_keep_summary_lines_with_positions():
    lines = [PrintedLine("Total Amount Due  Minimum Amount Due", (Piece(10, 90, "Total Amount Due"), Piece(120, 220, "Minimum Amount Due"))),
             PrintedLine("7,660.50  383.00", (Piece(12, 60, "7,660.50"), Piece(125, 160, "383.00"))),
             PrintedLine("03/11/2026 SHOP 10.00", (Piece(5, 200, "03/11/2026 SHOP 10.00"),)),
             PrintedLine("Thank you for banking with us", (Piece(5, 200, "Thank you"),))]
    assert [l.text for l in other_lines(lines)] == ["7,660.50  383.00"]

def test_the_statement_gives_its_other_lines():  # uses tests/fixtures/disguised.pdf
    st = read_statement(FIXTURE.read_bytes())
    assert all(isinstance(l, PrintedLine) and l.pieces for l in st.other)
    assert all(p.x0 <= p.x1 for l in st.other for p in l.pieces)
```
Note `other_lines` keeps only lines with an amount; the heading line above is fetched by the service in Task 2 from the full list, so `PdfStatement` also keeps `lines: list[PrintedLine]` for the service but the worker sends only `other` plus, for each other line, the line printed just above it (`"above": {...} | null`). Add `PrintedLine.above: PrintedLine | None = None` (set only on lines returned by `other_lines`).

Worker test (integration): the isolated reader's `other` round-trips (texts and piece x positions equal to `read_statement`'s).

- [ ] **Step 2:** Run `pytest tests/test_import_pdf.py tests/integration/test_pdf_worker.py` — Expected: FAIL (names not defined).
- [ ] **Step 3:** Implement. `_page_lines` returns `list[PrintedLine]` built from the kept pieces of `_join_line` (refactor `_join_line` to return the kept `[x0, x1, text]` list and join it in one place). `parse_lines` keeps taking `list[str]`. Cap 200.
- [ ] **Step 4:** Run the PDF tests and the whole `tests/test_import_pdf.py tests/test_pdf_glyphs.py tests/integration/test_pdf_worker.py` — Expected: PASS.
- [ ] **Step 5:** Commit `feat(import): the PDF reader keeps where each piece sits and returns the statement's other lines`.

### Task 2: Anchors, figures and checks (pure service)

**Files:**
- Create: `backend/app/services/statement_layouts.py`
- Test: `backend/tests/test_statement_layouts.py`

**Interfaces:**
- Consumes: `PrintedLine`, `Piece` (Task 1); `import_pdf._AMOUNT`.
- Produces:
  - `FIGURES = ("total_due", "previous_balance", "credits", "charges", "minimum_due")`
  - `@dataclass(frozen=True) class Anchor: label: str; where: Literal["same_line", "below"]; index: int` (same_line: 0-based amount after the label; below: unused, 0)
  - `clean_label(text: str) -> str`
  - `propose_anchor(line: PrintedLine, piece_index: int) -> Anchor | None` (the clicked piece holds an amount; label = words before it on the same line, else the `above` line's piece whose centre is closest)
  - `parse_figure(text: str) -> Decimal | None` (reader's amount rule; CR/minus/brackets → negative)
  - `find_figures(lines: list[PrintedLine], anchors: dict[str, Anchor]) -> dict[str, Decimal | None]`
  - `@dataclass class Check: name: str; statement: Decimal; read: Decimal; difference: Decimal; ok: bool`
  - `checks(amounts: list[Decimal], figures: dict[str, Decimal | None]) -> list[Check]` (names `charges`, `credits`, `balance`; charges = sum of positive amounts; credits = −sum of negatives; balance: previous − credits + charges vs total_due; each only when its figures exist)
  - `suggest(layouts: list[tuple[uuid.UUID, bool, dict[str, Anchor]]], lines) -> list[uuid.UUID]` (tuple: id, is_own, anchors; all labels found; own first, then most figures; ≤3)

- [ ] **Step 1: Write failing tests** (names and assertions):
  - `test_clean_label_drops_digits_signs_and_case`: `clean_label("Total Amount Due (₹) 4315XXXX0003") == "total amount due"`; 80-char input → `len(...) <= 60`.
  - `test_propose_same_line`: line pieces `["Total Amount Due", "7,660.50"]`, click 1 → `Anchor("total amount due", "same_line", 0)`.
  - `test_propose_below_takes_the_closest_heading`: above `["Total Amount Due"(10-90), "Minimum Amount Due"(120-220)]`, values `["7,660.50"(12-60), "383.00"(125-160)]`, click 1 → `Anchor("minimum amount due", "below", 0)`.
  - `test_find_figures_both_ways_and_markers`: `total_due` same_line "Total Amount Due 1,23,456.00" → `Decimal("123456.00")`; `previous_balance` below over "2,000.00 CR" → `Decimal("-2000.00")`; a missing label → `None`.
  - `test_labels_in_transaction_lines_are_ignored` (Review Focus 1): lines `"03/11/2026 TOTAL AMOUNT DUE STORE 500.00"` then `"Total Amount Due 900.00"` → `900.00`.
  - `test_checks`: amounts `[100, 50, -30]`, figures `charges=150, credits=30, previous_balance=500, total_due=620` → three checks all ok; with `charges=160` → charges check `ok is False, difference == Decimal("-10.00")` (read − statement); figures without `credits` → no credits check.
  - `test_suggest_orders_own_first_then_most_found_max_three`.
- [ ] **Step 2:** Run `pytest tests/test_statement_layouts.py` — Expected: FAIL (module missing).
- [ ] **Step 3:** Implement. Label match: whole words, case-insensitive, on a line's text with digits removed; only lines whose text does not match `import_pdf._START`. `below`: the next line in the full list; amount piece whose centre is closest to the label piece's centre.
- [ ] **Step 4:** Run — Expected: PASS.
- [ ] **Step 5:** Commit `feat(import): statement layout anchors, figures and total checks`.

### Task 3: Table, model, RLS and card link

**Files:**
- Create: `backend/migrations/versions/0038_statement_layouts.py`, `backend/app/models/statement_layout.py`
- Modify: `backend/app/models/account.py` (`statement_layout_id`), `backend/app/models/__init__.py`, `backend/app/db/rls.py` (register the table's special policy so test schema setup gets it)
- Test: `backend/tests/integration/test_statement_layout_rls.py`

**Interfaces:**
- Produces: table `statement_layout(id uuid pk, household_id uuid null fk household on delete cascade, name varchar(80) not null, bank varchar(80) not null default '', anchors jsonb not null, status varchar(10) not null default 'private', source_id uuid null fk statement_layout on delete set null, admin_note varchar(300) null, decided_at timestamptz null, created_by uuid null, created_at, updated_at)`; check constraint on status values; `account.statement_layout_id uuid null fk statement_layout on delete set null`.
- Policies (ENABLE + FORCE): `statement_layout_read` FOR SELECT USING `household_id = app_current_household() OR (household_id IS NULL AND status = 'shared')`; `statement_layout_write` FOR INSERT/UPDATE/DELETE USING and WITH CHECK `household_id = app_current_household()`. Grants: `ww_app` SELECT/INSERT/UPDATE/DELETE; `ww_system` SELECT, INSERT, UPDATE (admin path; it already bypasses RLS) — no DELETE. Same `DO $$ IF EXISTS role` guard as 0034.
- Migration: adding a nullable column to `account` needs no FORCE toggle (see 0037's note).

- [ ] **Step 1: Write failing tests:** `test_an_organisation_sees_its_own_and_shared_layouts_only` (org A private + offered, org B private, a NULL-household shared row, a NULL-household withdrawn row → A sees its 2 + the shared one; B sees its 1 + shared); `test_an_organisation_cannot_write_a_shared_row` (UPDATE of the shared row from A changes 0 rows; INSERT with NULL household fails); `test_deleting_a_layout_clears_cards`.
- [ ] **Step 2:** Run — Expected: FAIL (table missing).
- [ ] **Step 3:** Implement the migration (upgrade/downgrade) and models.
- [ ] **Step 4:** Run, then rehearse on a local copy: `alembic upgrade head`, `downgrade -1`, `upgrade head` against the test DB — Expected: PASS, no errors.
- [ ] **Step 5:** Commit `feat(import): statement_layout table with own and shared rows`.

### Task 4: Organisation API and the preview's totals

**Files:**
- Create: `backend/app/api/v1/statement_layouts.py`, `backend/app/schemas/statement_layout.py`
- Modify: `backend/app/api/v1/router.py`, `backend/app/api/v1/imports.py` (preview), `backend/app/schemas/import_transactions.py`, `backend/app/api/v1/accounts.py` (card layout), `backend/app/schemas/account.py` (`statement_layout_id`, `statement_layout_name` on read)
- Test: `backend/tests/integration/test_statement_layouts_api.py`

**Interfaces:**
- Consumes: Task 2 functions; Task 3 model.
- Produces (paths under `/api/v1`):
  - `GET /statement-layouts` → own (all statuses except withdrawn) + shared: `[{id, name, bank, status, own: bool, anchors, admin_note}]`
  - `POST /statement-layouts` `{name, bank, anchors: {figure: {label, where, index}}}` → 201; 422 without `total_due` or with an unknown figure; labels cleaned server-side with `clean_label`.
  - `PATCH /statement-layouts/{id}` (own only; an `offered` one returns to `private` first); `DELETE /statement-layouts/{id}` (own only).
  - `POST /statement-layouts/{id}/offer` (own `private`/`declined` → `offered`); `POST /statement-layouts/{id}/withdraw-offer` (`offered` → `private`).
  - `PUT /accounts/{id}/statement-layout` `{layout_id: uuid | null}` — card only, layout must be own or shared (else 404).
  - Preview form gains optional `layout_id`; response gains `other_lines: [{text, pieces: [{x0, x1, text}], above: {...} | null}]`, `totals: {layout_id, layout_name, withdrawn: bool, figures: {key: str|null}, checks: [{name, statement, read, difference, ok}]} | null`, `suggested_layouts: [{id, name, bank}]`. Layout used: form `layout_id`, else the card's. PDF only; CSV/QIF responses unchanged.
  - All writes need `account.manage` (403 otherwise).
- [ ] **Step 1: Write failing tests:** create/list/edit/delete; 422 without total_due; label with digits stored cleaned (Review Focus 3); offer/withdraw-offer transitions and editing an offered layout returns it to private; another org's id → 404 for PATCH, offer and card assignment (Review Focus 5); preview of `tests/fixtures/disguised.pdf` with a layout built from its own other lines returns `totals.checks` (all ok for a hand-made layout whose figures equal the fixture's sums — build the layout in the test from `other_lines`) and `suggested_layouts` contains it when the card has none; card with a withdrawn shared layout → `totals.withdrawn is True` and `checks == []` (Review Focus 4); member without `account.manage` → 403 on POST.
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** Run with `tests/integration/test_imports*.py tests/integration/test_support_read_only.py` too — PASS.
- [ ] **Step 5:** Commit `feat(import): statement layouts API and totals check in the PDF preview`.

### Task 5: Platform admin review

**Files:**
- Create: `backend/app/api/v1/admin_layouts.py`
- Modify: `backend/app/api/v1/router.py`
- Test: `backend/tests/integration/test_admin_layouts.py`

**Interfaces:**
- Consumes: `admin_stats.require_product_admin`, `app.core.db.system_session`.
- Produces: `GET /admin/statement-layouts?status=offered|shared` → `[{id, name, bank, anchors, status, org_name, offered_at}]`; `POST /admin/statement-layouts/{id}/share` (offered → source back to `private`, new row `household_id NULL, status shared, source_id=id`, `decided_at`); `POST .../{id}/decline {note}` (offered → declined + note ≤300); `PATCH /admin/statement-layouts/{id}` (shared only: name, bank, anchors, labels cleaned); `POST .../{id}/withdraw` (shared → withdrawn). Every call: `require_product_admin`, then `system_session`; each writes an audit log row (`layout.share`, `layout.decline`, `layout.edit_shared`, `layout.withdraw`).
- [ ] **Step 1: Write failing tests:** non-admin → 403 on every route; share makes a shared copy any org reads and leaves the source private; decline note visible to the owner in `GET /statement-layouts`; withdraw hides it from lists and suggestions; private (not offered) layouts never appear in the admin list.
- [ ] **Step 2–4:** FAIL → implement → PASS.
- [ ] **Step 5:** Commit `feat(admin): review, share, decline and withdraw statement layouts`.

### Task 6: Import screen — Statement totals panel and teaching

**Files:**
- Create: `frontend/src/components/StatementTotals.tsx`
- Modify: `frontend/src/components/Import.tsx`, `frontend/src/lib/api.ts` (types + `listStatementLayouts`, `createStatementLayout`, `setCardLayout`)
- Test: `frontend/src/components/__tests__/statementTotals.test.tsx`

**Interfaces:**
- Consumes: Task 4 response fields and endpoints.
- Produces: `<StatementTotals preview={ImportPreviewResponse} accountId={string} canManage={boolean} onLayoutChosen={(layoutId: string) => void} />`; choosing or saving a layout re-runs the preview with `layout_id` (the file is still in memory; a locked PDF needs the password again only if the card has no saved one — reuse the existing popup).
- Copy (exact): heading "Statement totals"; ok line "Matches the statement"; difference line "Differs by {amount} — fees or interest may be counted differently by your bank"; not found "Not found on this statement"; withdrawn "This layout was withdrawn; choose another"; teach button "Teach this statement"; save note "Only the label words are saved, never the amounts."
- [ ] **Step 1: Write failing tests:** checks render with the copy above; clicking an amount in the teach list then choosing "Total amount due" shows the proposed label words; Save is disabled until Total amount due is set; saving calls `createStatementLayout` with cleaned labels and then `setCardLayout`; people without `account.manage` see the picker but not "Teach this statement".
- [ ] **Step 2–4:** FAIL → implement → PASS, plus `npx tsc -b --noEmit`.
- [ ] **Step 5:** Commit `feat(import): statement totals panel and teaching a layout`.

### Task 7: Layouts list, card field, admin screen, privacy notice

**Files:**
- Create: `frontend/src/components/StatementLayouts.tsx` (own layouts: Edit name/bank, Delete, Offer to everyone, Withdraw offer, declined note), `frontend/src/components/AdminLayouts.tsx` (offered and shared lists with Share, Decline + note, Edit, Withdraw)
- Modify: `frontend/src/components/Accounts.tsx` (card details: "Statement layout: {name}" with Change and Remove, next to the statement password field; layouts list section for `account.manage`), `frontend/src/App.tsx` (admin route next to Signups), `frontend/src/legal/pages.tsx`, `frontend/src/legal/legal.test.ts`
- Test: `frontend/src/components/__tests__/statementLayouts.test.tsx`, `adminLayouts.test.tsx`
- Privacy sentence (exact, in the "who can see it" list): "**Statement layouts you offer.** If you offer a statement layout to everyone, the CountPanda administrator sees its name, bank and label words; once shared, every CountPanda user can pick it. A layout never holds amounts from your statements."
- [ ] **Step 1: Write failing tests:** offer/withdraw buttons follow status; declined note shown; admin Share/Decline call the endpoints; legal test requires "Statement layouts you offer" and "never holds amounts".
- [ ] **Step 2–4:** FAIL → implement → PASS; full frontend run, `tsc`, `npm run build`.
- [ ] **Step 5:** Commit `feat(import): statement layouts list, card field, admin review screen; privacy notice`.

### Task 8: Whole-branch verification

- [ ] Full backend suite (`-n 4`), full frontend suite, tsc, build — all green.
- [ ] Migration rehearsal on a copy of production before deploy (stage dir recipe in memory), up/down/up.
- [ ] The owner runs their real ICICI statement locally (counts and match results only) before deploy.
