# Primary and Secondary Amounts Side by Side — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every save needs equal secondary parts on both sides. Entries show Primary, Secondary and Total for everyone; Secondary reads 0 without access. Tabular reports split every figure column into Primary | Secondary | Total.

**Architecture:**
- **Server rule.** A new check runs after the existing "locked entries" check on create, edit and correct.
- **Reports.**
  - Each split report is built three times from one cached database read, once per part. `LedgerRow.only(part)` picks the part.
  - A pure merge (`reporting/parts.py`) puts the three results together column by column. Total = Primary + Secondary in every cell, except percent rows, which take the Total run's figure.
  - The Total column keeps today's key and kind, so charts, the dashboard and existing tests keep reading it unchanged.
- **Frontend.**
  - The form's rows carry `primary` and `secondary`.
  - `GET /projects` tells the form per project whether Secondary may be entered.

**Tech Stack:** FastAPI, async SQLAlchemy 2, Postgres, pytest; React + TypeScript + Tailwind, vitest.

**Spec:** `docs/superpowers/specs/2026-12-20-equal-hidden-parts-design.md`

## Global Constraints

- **Refusal for unequal secondary parts:** 422 with detail exactly `the secondary part must be the same on both sides`. It names no figures. It applies to create, edit and correct, drafts included.
- **"Locked entries" comes first.** A member without access who sends any secondary part still gets 403 `LOCKED` ("locked entries") first. The new 422 runs after `assert_may_hide`.
- **Not checked:** reversals (`mirror_lines`), backup restore, opening balances (`services/opening.py`).
- **Form message:** `Secondary amounts must be the same on both sides.`
- **Reports that split:** trial-balance, profit-loss, balance-sheet, cash-flow-statement, net-worth (table only) and the entries report.
- **Reports that don't split:** calendar, revaluation, exchange-difference, the net-worth chart, and analysis. Analysis is a chart-led report, so it stays on one figure (see Task 4).
- **Columns:**
  - Part columns use the key `f"{key}~primary"` / `f"{key}~secondary"` and kind `"part"`.
  - The Total column keeps the original `key` and `kind`.
  - Every one of the three carries `part` (`"primary"` | `"secondary"` | `"total"`) and `group` (the original key).
  - Order within a group: Primary, Secondary, Total.
  - `change` / `change_pct` stay single columns with `part = None`.
- **Change columns:** "Change" and "Change %" are worked out on Total.
- **Percent rows** (`savings_rate`, `net_worth_pct`): each part is its own percent, and Total is the Total run's figure.
- **Currency conversion:** each part is converted and `clean()`ed separately. Total = the sum of the two.
- **`balanced`:** worked out for everyone (no `restricted` gate), on Total.
- **Removed:**
  - `ReportParams.primary_only`, the `primary_only` query parameter, the FilterBar "Hide the shadow part" toggle.
  - `RESTRICTED_NOTE` in exports, and the notes "Some amounts are hidden from you, so totals may not balance.", "Some amounts may be hidden from you." and "Hidden amounts are not copied."
  - The "primary view" badge.
- **Kept:** the `restricted` flag in API responses.
- **Templates and recurring rules** keep one plain amount per line (the primary part, as today).
- **Branch:** work on `equal-secondary-parts`. Do not merge, push or deploy.

## Review Focus

1. **A row whose Total is 0 while Primary and Secondary aren't** (P 50, S −50) must still appear with show-zero off, in its tree position. Test: Task 4 `test_merge_keeps_a_row_only_one_part_has`.
2. **A currency used only in secondary parts**, in the "as entered" view, must give the same currency columns in all three runs. Rows are projected, never filtered. Test: Task 4 `test_entered_view_columns_split_per_currency`.
3. **A missing exchange rate:** the merged report has no columns and no rows, like today, and nothing crashes. Test: Task 4 `test_merge_of_an_incomplete_report_shows_nothing`.
4. **Compare columns beside a percent row:** Change % stays blank, and Change comes from the Total run. Test: Task 4 `test_merge_change_columns_use_total`.
5. **A mixed member** (full amounts in project A, not in B) with projects side by side: B's Secondary is 0 and A's is real. Test: Task 4 `test_mixed_member_sees_secondary_only_where_allowed`.

---

### Task 1: Refuse unequal secondary parts on every save

**Files:**
- Modify: `backend/app/services/txn_lifecycle.py` (add the check beside `assert_may_hide`, lines 39–43)
- Modify: `backend/app/api/v1/transactions.py:183-184, 386-387, 498-499` (call it after each `assert_may_hide`)
- Modify: integration seeds that post one-sided splits (found in Step 5)
- Test: `backend/tests/integration/test_equal_secondary.py` (new)

**Interfaces:**
- Produces: `assert_secondary_even(lines: list[TransactionLine]) -> None` in `app/services/txn_lifecycle.py`.
  - It raises `HTTPException(422, "the secondary part must be the same on both sides")`.
  - It sums `ln.shadow_amount` per `ln.direction`. Built lines remember their hidden part, so this works before flush.
  - Export the constant `UNEVEN_SECONDARY = "the secondary part must be the same on both sides"`.

- [ ] **Step 1: Write the failing tests** in `test_equal_secondary.py`. Use the `env` fixture, `auth(dev(...))`, `set_org_currency` and the `_line` helper pattern from `test_hidden_at_rest_figures.py`. Use an owner and accounts `1120` (bank) / `4100` (income).

```python
UNEVEN = "the secondary part must be the same on both sides"

@pytest.mark.parametrize("status", ["draft", "posted"])
async def test_one_sided_secondary_is_refused(env, status):
    # bank 100 (70 + 30) / income 100 plain
    r = await _create(w, status, [_line(bank, "debit", "100", "70"), _line(income, "credit", "100")])
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN

async def test_uneven_secondary_is_refused(env):
    # bank 100 (70 + 30) / income 100 (90 + 10)
    assert r.status_code == 422 and r.json()["detail"] == UNEVEN

async def test_equal_secondary_is_accepted(env):
    # bank 100 (70 + 30) / income 100 (70 + 30)
    assert r.status_code == 201

async def test_edit_and_correct_refuse_uneven_secondary(env):
    # PATCH a draft's lines to the one-sided set; POST /transactions/{id}/correct with it on a posted entry
    assert both 422 with detail UNEVEN

async def test_locked_entries_comes_before_uneven(env):
    # an admin without transaction.view_shadow sends the one-sided set
    assert r.status_code == 403 and r.json()["detail"] == "locked entries"
```

- [ ] **Step 2: Run them and watch them fail**

Run (from `backend/`): `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/ww_test2 uv run --with "psycopg[binary]" pytest tests/integration/test_equal_secondary.py -q -p no:cacheprovider`

Expected: the one-sided, uneven and edit/correct tests FAIL (201/200 instead of 422). The other two pass.

- [ ] **Step 3: Implement `assert_secondary_even`** and call it right after `assert_may_hide` in create, edit and correct.

- [ ] **Step 4: Run the file again.** Expected: all pass.

- [ ] **Step 5: Run the full integration suite and fix old seeds.** Run it in the background; it takes about 15–20 minutes.
  - Every failure whose response is the new 422 comes from a seed posting one-sided or uneven splits. Make that seed equal on both sides and recompute the figures the test checks from its docstring.
  - Known case: `test_hidden_at_rest_figures.py` E2 becomes `_line(income, "credit", "50", "20")`.
    - Its docstring then reads "split on both sides".
    - `INCOME["restricted"]` becomes `D(240)`. Owner and mixed stay as they are.
  - A test that exists to prove one-sided drafts save is now wrong by design. Rewrite it to expect 422.

Expected: the whole suite is green.

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/txn_lifecycle.py backend/app/api/v1/transactions.py backend/tests/integration
git commit -m "feat(entries): secondary parts must be the same on both sides"
```

---

### Task 2: Projects say whether the caller sees full amounts

**Files:**
- Modify: `backend/app/schemas/project.py` (`ProjectRead`)
- Modify: `backend/app/api/v1/projects.py:50, 76, 112`
- Modify: `frontend/src/lib/api.ts:173` (`Project`)
- Test: `backend/tests/integration/test_equal_secondary.py`

**Interfaces:**
- Produces:
  - `ProjectRead.full_amounts: bool = False`. It fails closed.
  - In `projects.py`, `_read(ctx: RequestContext, project: Project) -> ProjectRead`, built as `model_validate(project)` plus `full_amounts=ctx.can_view_shadow(project.id)`. List, create and update all return through it.
  - TypeScript: `Project.full_amounts?: boolean`.

- [ ] **Step 1: Write the failing test**

```python
async def test_projects_say_who_may_enter_secondary(env):
    # owner: every project full_amounts True; admin without transaction.view_shadow: False
    assert {p["full_amounts"] for p in owner_projects} == {True}
    assert {p["full_amounts"] for p in restricted_projects} == {False}
```

- [ ] **Step 2: Run it.** Expected: FAIL with `KeyError: 'full_amounts'`.
- [ ] **Step 3: Implement** `full_amounts` and `_read`, and add the field to the TS `Project`.
- [ ] **Step 4: Run it.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(projects): tell the form where secondary amounts may be entered`.

---

### Task 3: Report plumbing — per-part rows, one cached read, no screen-share switch

Figures don't change in this task. Only the plumbing that Task 4 needs is added.

**Files:**
- Modify: `backend/app/services/reporting/values.py` (`LedgerRow`)
- Modify: `backend/app/services/reporting/query.py` (`ledger_rows`)
- Modify: `backend/app/services/reporting/context.py` (`ReportParams`, `ReportContext`, `build_context`)
- Modify: `backend/app/services/reporting/statements.py` (`_rows`, the two `rc.restricted` gates)
- Modify: `backend/app/services/reporting/analysis.py` (`net_worth`, `analysis` use `rc.rows`)
- Modify: `backend/app/api/v1/reports.py` (drop `primary_only` at lines 47, 59, 142, 193, 199)
- Modify: `frontend/src/lib/reportParams.ts`, `frontend/src/components/reports/FilterBar.tsx`, `frontend/src/components/reports/Reports.tsx:151, 264-268`, `frontend/src/components/reports/DrillDown.tsx:20, 72`
- Test: `backend/tests/test_reporting_values.py`, `backend/tests/integration/test_statements.py:174` (rewrite), `frontend/src/lib/__tests__/reportParams.test.ts`

**Interfaces:**
- Produces:
  - `Part = Literal["primary", "secondary", "total"]` in `values.py`.
  - `LedgerRow.secondary: Decimal = ZERO`. This is the secondary share already included in `amount`.
  - `LedgerRow.only(self, part: Part) -> LedgerRow`:
    - `"primary"` gives `amount - secondary`, with secondary 0.
    - `"secondary"` gives `amount = secondary`.
    - `"total"` gives `self`.
  - `ReportContext.part: Part = "total"`.
  - `async ReportContext.rows(**kwargs) -> list[LedgerRow]`:
    - It calls `ledger_rows` once per distinct set of arguments. Sets and lists become sorted tuples in the cache key.
    - It caches the raw rows on the context and returns `[r.only(self.part) for r in raw]`.
    - It defaults `household_id`, `view`, `project_ids` and `date_to=params.date_to`.
  - `statements._rows(rc, **kw)` becomes a thin wrapper over `rc.rows`.

- [ ] **Step 1: Write the failing unit test** in `test_reporting_values.py`:

```python
def test_a_row_gives_each_part():
    row = LedgerRow(..., amount=D("100"), secondary=D("30"))
    assert row.only("primary").amount == D("70") and row.only("primary").secondary == 0
    assert row.only("secondary").amount == D("30")
    assert row.only("total") is row
```

- [ ] **Step 2: Run it.** Command: `uv run pytest tests/test_reporting_values.py -q -p no:cacheprovider`. Expected: FAIL (`secondary` is not a field).

- [ ] **Step 3: Implement.**
  - **`ledger_rows`** keeps the signed hidden sum per key in a second dict, so `amount = primary + hidden` and `secondary = hidden`.
  - **`ReportContext.rows`** and `part`, as in Interfaces.
  - **Callers:** statements, `net_worth` and `analysis` read through `rc.rows`.
  - **Remove `primary_only`** everywhere: `ReportParams`, `build_context` lines 268–271, API params, frontend filter state, the FilterBar toggle and its `canSeeFullAmounts` prop, the DrillDown query and the Reports notice.
  - **Remove the gates** `if not rc.restricted:` around `balanced` in `trial_balance` and `balance_sheet`, so `balanced` is always worked out.

- [ ] **Step 4: Rewrite `test_restricted_member_and_primary_only_see_primary_amounts`.** Rename it `test_restricted_member_sees_primary_amounts_and_balanced`. Drop the `primary_only` half. Assert that the restricted caller's trial balance has `balanced is True`.

- [ ] **Step 5: Run the checks.**
  - Unit suite: `uv run pytest tests -q --ignore=tests/integration -p no:cacheprovider`.
  - Integration: `tests/integration/test_statements.py`, `test_drilldown.py`, `test_export.py`, `test_hidden_at_rest_figures.py`.
  - Frontend: `npx vitest run` and `npx tsc -b --noEmit`.

  Expected: all green. A test asserting `balanced is None` for a restricted caller now expects `True`.

- [ ] **Step 6: Commit** `refactor(reports): per-part ledger rows and one cached read; drop the screen-share switch`.

---

### Task 4: Split report columns into Primary | Secondary | Total

**Files:**
- Create: `backend/app/services/reporting/parts.py`
- Modify: `backend/app/schemas/report.py` (`ReportColumn.part`, `ReportColumn.group`, `ReportRow.percent`)
- Modify: `backend/app/services/reporting/table.py` (pass `percent=line.is_percent` into `ReportRow`)
- Modify: `backend/app/api/v1/reports.py` (wrap trial-balance, profit-loss, balance-sheet, cash-flow-statement, net-worth)
- Test: `backend/tests/test_reporting_parts.py` (new, pure), `backend/tests/integration/test_report_parts.py` (new)

**Interfaces:**
- Consumes: `ReportContext.part`, `ReportContext.rows` (Task 3).
- Produces:
  - `ReportColumn.part: str | None = None` and `ReportColumn.group: str | None = None`.
  - `ReportRow.percent: bool = False`.
  - `merge_parts(primary: R, secondary: R, total: R) -> R`. Here `R` is a `ReportResponse` subclass. The function is pure.
  - `async split_parts(rc: ReportContext, build: Callable[[ReportContext], Awaitable[R]]) -> R`. It runs `build` with `rc.part` set to primary, then secondary, then total, and returns `merge_parts`.

**The merge (`merge_parts`):**
1. If `total.complete` is false, return `total` unchanged.
2. **Columns.** All three runs have the same column keys (assert it). For each of total's columns:
   - `change` and `change_pct` are kept as they are.
   - Every other column `c` becomes three columns:
     - `c` with key `f"{c.key}~primary"`, kind `"part"`, part `"primary"`, group `c.key`;
     - the same with `secondary`;
     - `c` itself with part `"total"` and group `c.key`.
3. **Row order.** Take total's row keys in order. Then walk the primary run, then the secondary run. A key not yet placed goes right after the key before it in that run, or first if it has none.
4. **Cells.** For each row and each original non-change index `j`, take `p`, `s` and `t`. A run that lacks the row gives `None`.
   - All three `None`: the three cells are `None`.
   - Percent row: the cells are `p`, `s`, `t` as they are.
   - Otherwise: the cells are `p or 0`, `s or 0` and `clean((p or 0) + (s or 0))`.
5. **Change columns.**
   - For a percent row, copy total's `change` and `change_pct` cells.
   - Otherwise, take the merged Total of the current column (Tc) and of the comparison column (Tp):
     - `change = Tc - Tp` when both are present.
     - `change_pct = change / abs(Tp) * 100` when `Tp` is not zero.
6. **Drill links.** Each non-`None` cell gets the first non-`None` of total's, primary's or secondary's drill at `j`.
7. **Everything else** comes from total: `balanced`, `series`, `shares`, `monthly` and the meta fields (`total.model_copy(update={"columns": ..., "rows": ...})`).

Analysis stays unsplit. Its table is a share list read beside the chart, and its `shares` and row order are by Total.

- [ ] **Step 1: Write the failing pure tests** in `test_reporting_parts.py`. Build three small `ReportResponse` objects by hand.

```python
def test_merge_splits_each_column_in_order():
    # one column "total", row "a": p=70, s=30, t=100
    keys = [c.key for c in merged.columns]
    assert keys == ["total~primary", "total~secondary", "total"]
    assert merged.rows[0].values == [D(70), D(30), D(100)]
    assert [c.part for c in merged.columns] == ["primary", "secondary", "total"]

def test_merge_keeps_a_row_only_one_part_has():
    # total run lacks row "b" (t = 0); primary has b=50 after "a"; secondary has b=-50
    assert [r.key for r in merged.rows] == ["a", "b", "c"]
    assert row("b").values == [D(50), D(-50), D(0)]

def test_merge_change_columns_use_total():
    # cols total + compare; row "net": current p70 s30, previous p40 s10
    assert change == D(50) and change_pct == D(100)
    # percent row: change/change_pct copied from the total run (pct None)

def test_merge_percent_rows_keep_each_part():
    # savings_rate percent=True: p=10, s=None (income 0), t=8
    assert values == [D(10), None, D(8)]

def test_merge_of_an_incomplete_report_shows_nothing():
    assert merged.columns == [] and merged.rows == []
```

- [ ] **Step 2: Run it.** Command: `uv run pytest tests/test_reporting_parts.py -q -p no:cacheprovider`. Expected: FAIL (`ModuleNotFoundError: app.services.reporting.parts`).

- [ ] **Step 3: Implement** the schema fields, `ReportRow.percent` in `build_response`, and `parts.py`. Wire `split_parts` into the five endpoints, for example `await _deliver(rc, await split_parts(rc, statements.trial_balance), fmt)`.

- [ ] **Step 4: Run it.** Expected: PASS.

- [ ] **Step 5: Write the failing integration tests** in `test_report_parts.py`.
  - World: an owner; a restricted admin (`signed(..., org_role="admin", permissions=["transaction.create", "report.view"])`); bank `1120`, income `4100`, expense `5300`.
  - Entry X: bank debit 100 (70 + 30) / income credit 100 (70 + 30), on 2026-03-01.
  - Entry Y: expense debit 60 (0 + 60) / bank credit 60 (0 + 60), on 2026-03-02.

```python
async def test_owner_sees_each_part(env):
    pl = await report(client, own, "profit-loss", date_from="2026-01-01")
    assert (value(pl, "total:income", "total~primary"), value(pl, "total:income", "total~secondary"),
            value(pl, "total:income", "total")) == (D(70), D(30), D(100))

async def test_trial_balance_puts_each_part_on_its_own_side(env):
    tb = await report(client, own, "trial-balance")
    # bank: primary net debit 70, secondary net credit 30
    assert [value(tb, f"account:{bank}", k) for k in
            ("total:debit~primary", "total:debit~secondary", "total:debit",
             "total:credit~primary", "total:credit~secondary", "total:credit")] == \
           [D(70), D(0), D(70), D(0), D(30), D(30)]
    assert tb["balanced"] is True

async def test_without_access_secondary_is_zero_and_total_is_primary(env):
    for name in ("trial-balance", "profit-loss", "balance-sheet", "cash-flow-statement", "net-worth"):
        rep = await report(client, rm, name, date_from="2026-01-01")
        for c in (c for c in rep["columns"] if c.get("part") == "secondary"):
            assert all(value(rep, r["key"], c["key"]) in (None, D(0)) for r in rep["rows"])
    tb = await report(client, rm, "trial-balance")
    assert tb["balanced"] is True

async def test_periods_side_by_side_split_each_period(env):
    pl = await report(client, own, "profit-loss", date_from="2026-01-01", columns="month")
    assert value(pl, "total:income", "month:2026-03-01~secondary") == D(30)

async def test_entered_view_columns_split_per_currency(env):
    tb = await report(client, own, "trial-balance", currency_view="entered")
    assert [c["key"] for c in tb["columns"]][:3] == ["INR:debit~primary", "INR:debit~secondary", "INR:debit"]

async def test_mixed_member_sees_secondary_only_where_allowed(env):
    # reuse _world from test_hidden_at_rest_figures (E2 made even in Task 1)
    tb = await report(client, w["mx"], "trial-balance", columns="project")
    bank = f"account:{w['bank']}"
    assert value(tb, bank, f"{w['a']}:debit~secondary") == D(60)
    assert value(tb, bank, f"{w['b']}:debit~secondary") == D(0)
    assert value(tb, bank, f"{w['b']}:debit~primary") == D(145)
```

- [ ] **Step 6: Run them.** Expected: they FAIL before Step 3's wiring and PASS after. Then re-run `test_statements.py`, `test_export.py`, `test_drilldown.py`, `test_hidden_at_rest_figures.py` and `test_signup_report.py`. They should still pass, because the Total column keeps its key.

- [ ] **Step 7: Commit** `feat(reports): every figure column splits into primary, secondary and total`.

---

### Task 5: Exports carry the split columns

**Files:**
- Modify: `backend/app/services/reporting/export.py` (`_column_heads`, `header_block`, `_places`)
- Test: `backend/tests/integration/test_export.py`

**Interfaces:**
- Consumes: `ReportColumn.part`, `ReportRow.percent` (Task 4).
- Produces: a column with `part` gets the heading `f"{today's heading}: {PART_LABEL[part]}"`, where `PART_LABEL = {"primary": "Primary", "secondary": "Secondary", "total": "Total"}`.

- [ ] **Step 1: Write the failing tests.**
  - `test_csv_heads_name_each_part`: the owner's P&L CSV header row contains `Total (INR): Primary`, `Total (INR): Secondary` and `Total (INR): Total`. Use the heading format `_column_heads` produces today, with the suffix added.
  - Same check for XLSX row values.
  - `RESTRICTED_NOTE` no longer appears for a restricted caller. Update any existing assertion that expected it.
- [ ] **Step 2: Run** `tests/integration/test_export.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Add the part suffix.
  - Delete `RESTRICTED_NOTE` and the branch that adds it.
  - `_places` treats `row.percent` as 2 places, in addition to today's key check.
- [ ] **Step 4: Run it.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(export): exports name the primary, secondary and total columns`.

---

### Task 6: The entries report shows each part

**Files:**
- Modify: `backend/app/schemas/report.py` (`EntryRow`, `CurrencySubtotal`, `EntriesReport`)
- Modify: `backend/app/services/reporting/drilldown.py:116-200` (`entries`)
- Modify: `frontend/src/lib/api.ts` (matching types), `frontend/src/components/reports/DrillDown.tsx:107-150`
- Test: `backend/tests/integration/test_report_parts.py`

**Interfaces:**
- Produces:
  - `EntryRow.primary: Decimal`, `EntryRow.secondary: Decimal`, `EntryRow.converted_primary: Decimal | None`, `EntryRow.converted_secondary: Decimal | None`.
    - `amount` and `converted` stay as Totals.
    - `converted` is `None` if either part is `None`, else the sum.
  - `CurrencySubtotal.primary`, `CurrencySubtotal.secondary`.
  - `EntriesReport.total_primary`, `EntriesReport.total_secondary`, with the same `None` rule as `total`.
  - Each part gets the existing sign rules and is converted on its own, then `clean`ed.

- [ ] **Step 1: Write the failing test.**
  - `test_entries_list_shows_each_part`: drilling into income for the owner gives entry X with `primary` 70, `secondary` 30, `amount` 100. The restricted admin gets 70, 0, 70.
  - The total fields match those figures.
- [ ] **Step 2: Run it.** Expected: FAIL (`KeyError: 'primary'`).
- [ ] **Step 3: Implement** the backend, then the DrillDown table:
  - The amount becomes three columns, Primary | Secondary | Total.
  - When converted, the converted amount gets the same three.
  - Subtotals and the total read `P … · S … · T …`.
- [ ] **Step 4: Run the checks.**
  - The integration test, plus `test_drilldown.py`.
  - `npx tsc -b --noEmit`.
  - Expected: green.
- [ ] **Step 5: Commit** `feat(reports): the entries behind a figure show each part`.

---

### Task 7: Form logic — Primary and Secondary per line

**Files:**
- Modify: `frontend/src/lib/txnForm.ts`
- Test: `frontend/src/lib/__tests__/txnForm.test.ts`

**Interfaces:**
- **`FormRow` fields:**
  - `amount` becomes `primary`.
  - `split_primary` becomes `secondary`.
  - `auto` stays and is now for Primary. A new `autoSecondary?: boolean` does the same for Secondary.
- **Removed:** `oneSidedSplit` and `hasHiddenAmounts`.
- **New functions:**
  - `secondaryTotals(rows: FormRow[]): { debit: bigint; credit: bigint }`.
  - `secondaryUneven(rows: FormRow[]): boolean`, true when the two differ.
  - `lineParts(l: TransactionLine): { primary: string; secondary: string; total: string }`. `secondary` is `l.shadow_amount ?? '0'` and `total` is `l.amount`.
  - `rowTotal(r: FormRow): string`, giving units → `unitsToString` of primary + secondary.
- **Unchanged signatures, new meaning:**
  - `formTotals(rows)` works on `primary`.
  - `rebalance(rows, editing?)` balances `primary` and `secondary` separately, each with its own auto flag, using today's rules per field.
- **`toBody`:**
  - `amount` = primary + secondary.
  - When secondary > 0, it adds `split_mode: 'absolute'` and `split_primary` = primary.
  - Otherwise it sends the plain amount.
- **`formFromTransaction`** fills `primary = l.primary_amount`. It fills `secondary = l.shadow_amount` when that is > 0, else `''`.
- **`templateLines`** uses `primary` and drops `secondary`.

- [ ] **Step 1: Update and add tests.** Rename the fields in existing tests, then add:

```ts
it('a line total is primary plus secondary', () => expect(rowTotal({ ...row, primary: '70', secondary: '30' })).toBe('100.0000'))
it('toBody sends the total and the primary as an absolute split', () => {
  expect(line).toEqual({ account_id: 'a', direction: 'debit', amount: '100.0000', split_mode: 'absolute', split_primary: '70' })
})
it('toBody sends a plain amount without secondary', () => expect(line.split_mode).toBeUndefined())
it('secondary must be the same on both sides', () => {
  expect(secondaryUneven([d('70', '30'), c('100', '')])).toBe(true)
  expect(secondaryUneven([d('70', '30'), c('70', '30')])).toBe(false)
})
it('fills the short side of each part separately', () => {
  // debit 70 + 30 typed, credit blank -> credit becomes 70 + 30
})
it('copies an entry with its primary and secondary', () => { /* shadow 30 -> secondary '30' */ })
it('a redacted line copies as primary with secondary blank', () => { /* shadow null -> '' */ })
it('lineParts shows 0 secondary for a redacted line', () => expect(lineParts(redacted).secondary).toBe('0'))
```

- [ ] **Step 2: Run** `npx vitest run src/lib/__tests__/txnForm.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** in `txnForm.ts`.
- [ ] **Step 4: Run** vitest for the file. Expected: PASS. `tsc` will fail in the components until Task 8.
- [ ] **Step 5: Commit together with Task 8.** This keeps `tsc` green at every commit.

---

### Task 8: Entry screens — two fields, three figures, no hints

**Files:**
- Modify: `frontend/src/components/TransactionForm.tsx` (line inputs around 300–340, the footer totals, Save enabling)
- Modify: `frontend/src/components/Transactions.tsx:94, 214-215`
- Modify: `frontend/src/components/TransactionDetail.tsx:103, 110-111`
- Modify: `frontend/src/components/Ledger.tsx:127`

**Interfaces:**
- Consumes: Task 7's functions and `Project.full_amounts` (Task 2).

- [ ] **Step 1: The form.**
  - **Line inputs.** Each line has Primary and Secondary inputs, followed by a read-only Total (`rowTotal`).
  - **Without access.** When the chosen project's `full_amounts !== true`, Secondary is `disabled` and shows `0`. Switching to such a project clears every row's `secondary` to `''`.
  - **Footer.** Debit and credit totals for Primary, Secondary and Total.
  - **Save** is disabled while either:
    - `secondaryUneven`, which shows `Secondary amounts must be the same on both sides.`; or
    - posting with `!formTotals(...).balanced`, with today's message.
  - The one-sided warning is removed.
  - On narrow screens, the three amount cells wrap below the account. Builder's choice within the existing Tailwind patterns.
- [ ] **Step 2: Lists and detail.**
  - Every line shows `P {primary} · S {secondary} · T {total}` through `lineParts` and `formatMoney`, for everyone.
  - Remove "Some amounts may be hidden from you.", the duplicate notice "Hidden amounts are not copied." and the Ledger "primary view" badge.
- [ ] **Step 3: Verify.**
  - `npx tsc -b --noEmit` and `npx vitest run`: green.
  - `grep -rn "hidden from you\|not copied\|primary view\|Hide the shadow" src` (from `frontend/`) prints nothing.
- [ ] **Step 4: Commit Tasks 7 and 8** `feat(entries): primary and secondary fields for everyone; secondary stays 0 without access`.

---

### Task 9: Report table — two-row headers

**Files:**
- Modify: `frontend/src/lib/api.ts` (`ReportColumn.part`, `group`; `ReportRow.percent`)
- Modify: `frontend/src/components/reports/format.ts`, `frontend/src/components/reports/ReportTable.tsx`, `frontend/src/components/reports/Reports.tsx:294-297`
- Test: `frontend/src/lib/__tests__/reportHeadings.test.ts`

**Interfaces:**
- Produces, in `format.ts`:
  - `headerGroups(report: ReportData): { key: string; label: string; span: number; split: boolean }[]`.
    - Consecutive columns with the same `group` form one span, labelled with `columnHeading(report, theTotalColumn)`.
    - Change columns are their own non-split span.
  - `partLabel(c: ReportColumn): string` gives `Primary` / `Secondary` / `Total`, or `''` when there is no part.

- [ ] **Step 1: Write the failing tests:**

```ts
it('groups split columns under one heading', () => {
  expect(headerGroups(report).map((g) => [g.label, g.span])).toEqual([['Total', 3], ['Change', 1]])
})
it('names each part', () => expect(report.columns.map(partLabel)).toEqual(['Primary', 'Secondary', 'Total', '']))
```

- [ ] **Step 2: Run** `npx vitest run src/lib/__tests__/reportHeadings.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **`ReportTable` header.** When any column has `part`, it renders two header rows:
    - first row: group cells with `colSpan`; non-split cells get `rowSpan={2}`;
    - second row: the part labels.
  - Otherwise it keeps today's single row.
  - **Net worth.** `Reports.tsx` reads the net worth delta and percent by key `${series.key}:change`, not `endIndex + 1`. Charts keep reading Total columns, whose key and kind are unchanged. Check `Charts.tsx`'s `kind === 'period'` filter and the flow diagram's column choice still pick Total.
- [ ] **Step 4: Run** `npx vitest run` and `npx tsc -b --noEmit`. Expected: green.
- [ ] **Step 5: Commit** `feat(reports): split columns under one heading per period or project`.

---

### Task 10: Whole-branch check

- [ ] **Step 1: Backend.**
  - Unit suite and the full integration suite (background, about 20 minutes).
  - Ruff on the changed files, compared with `main`: no new findings.
- [ ] **Step 2: Frontend.** `npx vitest run`, `npx tsc -b --noEmit`, `npm run build`.
- [ ] **Step 3: See it in the app.** Run the app locally (`run` skill) and check:
  - An owner entering 70 + 30 on both sides saves.
  - 70 + 30 on one side is blocked in the form.
  - A restricted member sees Secondary disabled at 0.
  - P&L by month shows Primary | Secondary | Total under each month.
  - The trial balance shows the both-sides case.
- [ ] **Step 4:** Report back. Merging, pushing and deploying wait for the owner.
