# Zakat Manager — Release 1 (Foundation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A person can switch Zakat Manager on or off in Profile, set their Zakat settings and Hijri anniversary, and keep a private Zakat card on their assets, with nobody else able to see any of it.

**Architecture:** Per-person rows (household_id + user_id) in three new tables under the household RLS policy, guarded in the app by one access function (switch on, own rows, no nominee, no acting-as → else 404). A pure Hijri service (Umm al-Qura via `hijridate`, tabular in-house) supplies every Hijri date. Frontend adds an Optional features card, a Zakat tab shown only when switched on, and a "Zakat details" part in the holding form.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, Postgres FORCE RLS; React 19, react-query, Tailwind; pytest, vitest.

**Spec:** `docs/superpowers/specs/2027-01-02-zakat-manager-design.md` (this plan covers §8 release 1 only: §7.1, §7.2 shell + Settings, §7.3 app_user/zakat_settings/zakat_card/zakat_audit, §7.4, §7.5, §7.11, §7.12, and the Umami line of §7.4).

## Global Constraints

- Switch off by default; when off, every `/zakat/*` endpoint answers **404** except `DELETE /zakat/data`; the Zakat tab and the holding form's Zakat part are absent.
- Zakat rows are the caller's only: `user_id == ctx.user.id`; nominees (`ctx.nominee`) and acting-as support (`ctx.acting_as`) get **404** on every Zakat endpoint (a nominee's RLS user is the owner, so RLS alone is not enough).
- No Zakat table is added to `services/backup.py` `TABLES`; account deletion removes the person's Zakat rows.
- No hard-coded currency, Hijri dates or Zakat rules. Hijri dates shown in the UI come from the server.
- Card fields: `share_pct` 0–100 (default 100), `day_offset` −2..2, `anniversary_month` 1–12, `anniversary_day` 1–30, `remind_days` ⊆ {30,14,7,0} (default {7,0}), purity fractions 24K=1, 22K=22/24, 21K=21/24, 18K=18/24, utensil silver 0.9.
- Disclaimer text, verbatim: "Zakat calculations may differ according to Islamic scholarly interpretations. CountPanda provides a financial calculation and recordkeeping tool, not a religious ruling. Please check your calculation with your local scholar."
- Switch card text, verbatim: title "Zakat Manager"; description "Calculate your annual Zakat, record distributions, track your remaining balance and manage reminders using the Hijri calendar."; note "Free for everyone. Only you see it, and only if you switch it on. Switching off hides it and keeps your records."
- Never claim scholar review anywhere.
- Privacy notice changes in this release; `LEGAL_UPDATED` is set to the release date at deploy.
- Only new dependency: `hijridate` (Python). Nothing new in the frontend.
- Release 1 shows only **Dashboard** (empty state) and **Settings** in the Zakat tab; Calculate, Distributions, History and reminders arrive in later releases and must not appear yet.

## Review Focus

1. A member switches Zakat on, then the **household owner or an admin** lists that holding's cards: they must see nothing (cards are per person even on shared assets). → Task 5 test `test_owner_never_sees_a_members_card`.
2. A holding the person **loses access to** (project access removed) after making a card: the card must stop being listed or editable, and must not leak the holding's name. → Task 5 test `test_card_hidden_when_project_access_is_removed`.
3. Anniversary **30 Sha'ban** (or any day 30) in a year where that month has 29 days: settings show day 29 with a note and keep 30 stored. → Task 1 test `test_day_30_falls_back_to_29_and_says_so`, Task 4 test `test_settings_keep_day_30`.
4. Switching **off and on again**: settings and cards come back unchanged; switching off never deletes. → Task 3 test `test_switch_off_keeps_records`.
5. **Support acting-as** and **open nominee** calls to every Zakat endpoint (including `DELETE /zakat/data`) get 404 and change nothing. → Task 6 test `test_access_matrix`.

---

### Task 1: Hijri calendar service

**Files:**
- Create: `backend/app/services/zakat/__init__.py` (empty), `backend/app/services/zakat/hijri.py`
- Modify: `backend/requirements.txt` (add `hijridate==<latest 2.x>`)
- Test: `backend/tests/test_zakat_hijri.py`

**Interfaces:**
- Produces:
  - `Calendar = Literal["umm_al_qura", "tabular"]`
  - `@dataclass(frozen=True) class HijriDate: year: int; month: int; day: int; approximate: bool = False`
  - `MONTH_NAMES: tuple[str, ...]` = ("Muharram", "Safar", "Rabi' al-Awwal", "Rabi' al-Thani", "Jumada al-Ula", "Jumada al-Akhirah", "Rajab", "Sha'ban", "Ramadan", "Shawwal", "Dhu al-Qa'dah", "Dhu al-Hijjah")
  - `to_hijri(d: date, calendar: Calendar, offset: int = 0) -> HijriDate`
  - `to_gregorian(h: HijriDate, calendar: Calendar, offset: int = 0) -> date`
  - `month_length(year: int, month: int, calendar: Calendar) -> int` (29 or 30)
  - `@dataclass(frozen=True) class Occurrence: hijri: HijriDate; gregorian: date; shortened: bool` (shortened = intended day 30 fell on 29)
  - `next_occurrence(month: int, day: int, on_or_after: date, calendar: Calendar, offset: int = 0) -> Occurrence`
  - `format_hijri(h: HijriDate) -> str` → "5 Sha'ban 1448 AH"

- [ ] **Step 1: Confirm the library.** `pip index versions hijridate` (or PyPI page): note latest 2.x version, MIT licence, Umm al-Qura range. If unavailable or not MIT, stop and report (do not substitute another package).
- [ ] **Step 2: Write the failing tests**

```python
def test_umm_al_qura_known_dates():
    assert to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura") == date(2024, 3, 11)
    assert to_gregorian(HijriDate(1446, 1, 1), "umm_al_qura") == date(2024, 7, 7)
    assert to_gregorian(HijriDate(1403, 2, 17), "umm_al_qura") == date(1982, 12, 2)
    assert to_hijri(date(2024, 3, 11), "umm_al_qura") == HijriDate(1445, 9, 1)

def test_tabular_epoch_and_cycle():
    assert to_gregorian(HijriDate(1, 1, 1), "tabular") == date(622, 7, 19)   # civil (Friday) epoch, proleptic Gregorian
    leap = {2, 5, 7, 10, 13, 16, 18, 21, 24, 26, 29}
    for y in range(1441, 1471):
        assert month_length(y, 12, "tabular") == (30 if y % 30 in leap else 29)
        assert [month_length(y, m, "tabular") for m in range(1, 12)] == [30, 29] * 5 + [30]

def test_round_trip_both_calendars():
    for cal in ("umm_al_qura", "tabular"):
        d = date(2020, 1, 1)
        while d < date(2030, 1, 1):
            assert to_gregorian(to_hijri(d, cal), cal) == d
            d += timedelta(days=13)

def test_calendars_stay_within_two_days():
    for y in range(1440, 1461):
        for m in range(1, 13):
            a = to_gregorian(HijriDate(y, m, 1), "umm_al_qura"); b = to_gregorian(HijriDate(y, m, 1), "tabular")
            assert abs((a - b).days) <= 2

def test_offset_moves_local_month_later():
    base = to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura")
    assert to_gregorian(HijriDate(1445, 9, 1), "umm_al_qura", offset=1) == base + timedelta(days=1)
    assert to_hijri(base + timedelta(days=1), "umm_al_qura", offset=1) == HijriDate(1445, 9, 1)

def test_next_occurrence_rolls_to_next_year():
    occ = next_occurrence(8, 5, date(2030, 12, 31), "umm_al_qura")
    assert occ.gregorian >= date(2030, 12, 31) and occ.hijri.month == 8 and occ.hijri.day == 5
    again = next_occurrence(8, 5, occ.gregorian + timedelta(days=1), "umm_al_qura")
    assert again.hijri.year == occ.hijri.year + 1 and 353 <= (again.gregorian - occ.gregorian).days <= 356

def test_day_30_falls_back_to_29_and_says_so():
    # find a year where Sha'ban has 29 days in Umm al-Qura, starting 1445
    y = next(y for y in range(1445, 1470) if month_length(y, 8, "umm_al_qura") == 29)
    start = to_gregorian(HijriDate(y, 1, 1), "umm_al_qura")
    occ = next_occurrence(8, 30, start, "umm_al_qura")
    assert occ.hijri == HijriDate(y, 8, 29) and occ.shortened is True

def test_outside_library_range_is_approximate():
    h = to_hijri(date(2090, 1, 1), "umm_al_qura")
    assert h.approximate is True and to_gregorian(h, "umm_al_qura") == date(2090, 1, 1)

def test_format():
    assert format_hijri(HijriDate(1448, 8, 5)) == "5 Sha'ban 1448 AH"
```

- [ ] **Step 3: Run** `pytest tests/test_zakat_hijri.py -q` → FAIL (module missing).
- [ ] **Step 4: Implement `hijri.py`.** Umm al-Qura through `hijridate.Hijri`/`Gregorian`; on the library's range error fall back to tabular and set `approximate=True`. Tabular: civil epoch JDN 1948440, leap years as in the test. Offset: `to_hijri(d, cal, off) = base_to_hijri(d - off days)`, `to_gregorian(h, cal, off) = base_to_gregorian(h) + off days`. `next_occurrence`: try the Hijri year of `on_or_after`, then the next; clamp day to `month_length`.
- [ ] **Step 5: Run** the tests → PASS. `ruff check app/services/zakat tests/test_zakat_hijri.py`.
- [ ] **Step 6: Commit** `feat(zakat): Hijri calendar service (Umm al-Qura and tabular, local offset)`

### Task 2: Tables, models and the switch column

**Files:**
- Create: `backend/migrations/versions/0044_zakat_foundation.py`, `backend/app/models/zakat.py`
- Modify: `backend/app/models/user.py` (two columns), `backend/app/models/__init__.py` (export), `backend/app/db/rls.py` (`HOUSEHOLD_SCOPED_TABLES` += "zakat_settings", "zakat_card", "zakat_audit"), `backend/tests/integration/system_role.py` (`PRODUCTION_SYSTEM_GRANTS` += SELECT on zakat_settings, zakat_card)
- Test: `backend/tests/integration/test_zakat_tables.py`, existing `test_migrations.py`

**Interfaces:**
- Produces: models `ZakatSettings`, `ZakatCard`, `ZakatAudit`; `AppUser.zakat_enabled: bool`, `AppUser.zakat_enabled_at: datetime | None`.
- Columns exactly as spec §7.3 for these three tables plus: `zakat_settings.rule_set` nullable (null = not chosen yet), `nisab_basis`/`debt_rule` nullable (null = rule-set default, used from release 2), `remind_*` columns present now (used from release 4). `zakat_card`: `holding_id`, `account_id`, `lending_id` nullable FKs `ON DELETE CASCADE`, check `num_nonnulls(holding_id, account_id, lending_id) = 1`, partial unique indexes `(user_id, holding_id) WHERE holding_id IS NOT NULL` (same for account, lending); `metal`, `usage`, `detail`, `form`, `share_pct numeric(5,2) default 100 check 0..100`, `weight_g numeric(14,4)`, `purity varchar(8)`, `purity_fraction numeric(5,4)`, `weight_allowance_pct numeric(5,2) default 0 check 0..100`, `treatment_override`, `not_mine bool default false`, `confirmed_at`, `note`. `zakat_audit`: entity, entity_id, action, before JSONB, after JSONB, at.
- Grants: ww_app SELECT, INSERT, UPDATE, DELETE on all three; ww_system SELECT on zakat_settings and zakat_card (account deletion now, reminders in release 4). FKs: household and app_user `ON DELETE CASCADE`.

- [ ] **Step 1: Failing tests** in `test_zakat_tables.py`:
  - `test_rls_isolates_households` — a card inserted under household A is invisible from a household B session (use the pattern of `test_notification_rls.py`).
  - `test_card_needs_exactly_one_target` — zero or two targets → IntegrityError.
  - `test_one_card_per_person_per_asset` — second card for same (user, holding) → IntegrityError; another user on the same holding → allowed.
  - `test_checks` — share 101, day_offset 3, anniversary_day 31, remind_days {5} each rejected.
  - In `test_migrations.py` the existing up/down/up and `test_production_system_grants_match_the_migrations` must pass with the new grants.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the migration on the `0042_debt_reminders.py`/`0043` pattern (create-if-missing, `GUC_FUNCTIONS` + `household_scoped_policy_sql`, guarded `DO $$` grants, `app_user` columns `zakat_enabled bool not null default false`, `zakat_enabled_at timestamptz null`); downgrade drops tables and columns. Models mirror it.
- [ ] **Step 4: Run** the new tests and `tests/integration/test_migrations.py` → PASS.
- [ ] **Step 5: Commit** `feat(zakat): tables for settings, private asset cards and audit (0044)`

### Task 3: Switch and access guard

**Files:**
- Create: `backend/app/services/zakat/access.py`, `backend/app/services/zakat/audit.py`, `backend/app/api/v1/zakat.py` (router, prefix `/zakat`), `backend/app/schemas/zakat.py`
- Modify: `backend/app/api/v1/me.py` (`GET/PUT /me/optional-features`), `backend/app/schemas/user.py` (`UserRead.zakat_enabled: bool`; `OptionalFeatures`), `backend/app/api/v1/router.py`
- Test: `backend/tests/integration/test_zakat_switch.py`

**Interfaces:**
- Produces:
  - `require_zakat(ctx: RequestContext) -> None` — raises 404 unless `ctx.user.zakat_enabled` and not `ctx.nominee` and not `ctx.acting_as`.
  - `require_person(ctx) -> None` — same without the switch check (for `DELETE /zakat/data`).
  - `async record(ctx, entity: str, entity_id: uuid.UUID | None, action: str, before: dict | None, after: dict | None) -> None` (adds a `ZakatAudit` row in the request session).
  - `class OptionalFeatures(BaseModel): zakat_manager: bool`; `GET /me/optional-features` → OptionalFeatures; `PUT /me/optional-features` (body OptionalFeatures) → OptionalFeatures; acting-as → 403. Switching on sets `zakat_enabled_at` the first time only.
  - `GET /zakat/status` → `{"enabled": true}` (used by tests and the UI as the simplest guarded endpoint).
- [ ] **Step 1: Failing tests**:
  - `test_off_by_default` — new user: `/me` has `zakat_enabled == False`; `GET /zakat/status` → 404.
  - `test_switch_on_then_status` — PUT true → `/zakat/status` 200.
  - `test_switch_off_keeps_records` — on, save settings and a card (via Task 4/5 endpoints once they exist; in this task insert rows directly through the model), off → 404 everywhere, on → same rows returned unchanged.
  - `test_acting_as_cannot_switch` — support header → 403; nominee header on `/zakat/status` → 404 even when the nominee's own switch is on.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(zakat): per-person switch and access guard`

### Task 4: Zakat settings and calendar API

**Files:**
- Modify: `backend/app/api/v1/zakat.py`, `backend/app/schemas/zakat.py`
- Test: `backend/tests/integration/test_zakat_settings.py`

**Interfaces:**
- Consumes: Task 1 functions; Task 3 guard and `record`.
- Produces:
  - `GET /zakat/settings` → `ZakatSettingsRead`: rule_set (null|hanafi|maliki|shafii|hanbali|custom), calendar, day_offset, anniversary_month, anniversary_day, currency, plus computed `anniversary: {hijri: str, gregorian: date, shortened: bool, approximate: bool} | null` and `today_hijri: str` (in the person's `time_zone`, default UTC). Defaults when no row: calendar umm_al_qura, offset 0, currency = user default_currency or household base_currency, others null.
  - `PUT /zakat/settings` (partial `ZakatSettingsIn`) → `ZakatSettingsRead`; creates the row on first save; audit before/after.
  - `GET /zakat/calendar?year=&calendar=&offset=` → `{"year": y, "month_lengths": [12 ints], "month_names": [...]}` for the Hijri picker.
- [ ] **Step 1: Failing tests**: `test_defaults_before_first_save`, `test_save_and_read_back`, `test_settings_keep_day_30` (stored day stays 30; `anniversary.shortened` True in a 29-day year — pick the year with Task 1's helper), `test_invalid_values_rejected` (calendar "gregorian", offset 3, month 13 → 422), `test_settings_changes_are_audited`, `test_settings_are_per_person` (two members each save; each reads only their own).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(zakat): settings and Hijri calendar API`

### Task 5: Private asset cards API

**Files:**
- Modify: `backend/app/api/v1/zakat.py`, `backend/app/schemas/zakat.py`; extract holding visibility from `backend/app/api/v1/holdings.py` `_visible` into a reusable function if it isn't importable cleanly (no behaviour change; existing holdings tests must stay green)
- Test: `backend/tests/integration/test_zakat_cards.py`

**Interfaces:**
- Produces:
  - `GET /zakat/cards` → list of `ZakatCardRead` for targets the caller can still see, each with `target: {"type": "holding"|"account"|"lending", "id", "name"}`.
  - `GET /zakat/cards?holding_id=` (or account_id / lending_id) → `ZakatCardRead | null`.
  - `PUT /zakat/cards` body `ZakatCardIn` (exactly one target id + fields) → upsert on (caller, target) → `ZakatCardRead`. Sets `confirmed_at` now.
  - `DELETE /zakat/cards/{id}` → 204.
  - Validation: target must be visible to the caller (holding via holdings visibility, account via account visibility, lending via project access) else 404; `metal` only for holdings of kind gold or other; `weight_g`/`purity`/`form`/allowance only with a metal; `purity_fraction` derived from `purity` (24K 1, 22K 22/24, 21K 21/24, 18K 18/24) unless purity is "other" (then required, 0 < f ≤ 1); `form="utensil"` with silver and no purity → 0.9.
  - Every create/update/delete → `record(...)` with before/after.
- [ ] **Step 1: Failing tests**:
  - `test_card_round_trip_for_gold` (22K, 50 g, allowance 2, share 50 → fraction 0.9167 rounded to 4 places).
  - `test_two_people_own_cards_on_same_gold` — owner and member each PUT their own share; each GET returns only their own.
  - `test_owner_never_sees_a_members_card` (Review Focus 1).
  - `test_card_hidden_when_project_access_is_removed` (Review Focus 2) — member loses access → card absent from list, PUT/GET by holding_id → 404, response never contains the holding name.
  - `test_metal_fields_only_for_metal_holdings` → 422 for weight on a stock.
  - `test_deleting_the_holding_removes_cards`.
  - `test_card_changes_are_audited`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** plus `tests/integration/test_holdings.py` → PASS.
- [ ] **Step 5: Commit** `feat(zakat): private per-person asset cards`

### Task 6: Delete-all, account deletion, backup exclusion, access matrix

**Files:**
- Create: `backend/app/services/zakat/forget.py`
- Modify: `backend/app/api/v1/zakat.py` (`DELETE /zakat/data`), the place that calls `notifications.forget_person` on account deletion (call `zakat.forget.forget_person(user_id)` next to it)
- Test: `backend/tests/integration/test_zakat_privacy.py`

**Interfaces:**
- Produces: `DELETE /zakat/data` body `{"confirm": "DELETE"}` → 204; deletes the caller's settings, cards and audit rows in this household, then writes one audit row `entity="all", action="delete_all"`, no content; works with the switch off; wrong confirm → 422. `async forget_person(user_id: uuid.UUID) -> int` deletes that person's Zakat rows in every household (find households with the system session, delete in a scoped session as `notifications.forget_person` does).
- [ ] **Step 1: Failing tests**:
  - `test_delete_all_needs_confirmation`, `test_delete_all_removes_everything_and_leaves_one_audit_row`, `test_delete_all_works_when_switched_off`.
  - `test_account_deletion_forgets_zakat` (drive the existing user-deleted path used in `test_account_deletion.py`).
  - `test_backup_never_contains_zakat` — export a backup after creating settings and cards; no key containing "zakat" anywhere in the JSON.
  - `test_access_matrix` (Review Focus 5) — for every Zakat endpoint (status, settings GET/PUT, calendar, cards GET/PUT/DELETE, data DELETE): acting-as support → 404; open nominee → 404; switch off → 404 (except data DELETE); another member reading a card id that isn't theirs → 404; no rows changed afterwards. Reuse `_world`, `_acting`, `_open_nominee` from `tests/integration/test_todos.py` by module import (as `test_system_role_jobs.py` does with `mails`).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(zakat): delete-all, account deletion and privacy checks`

### Task 7: Frontend API and the Optional features card

**Files:**
- Modify: `frontend/src/lib/api.ts` (types `ZakatSettings`, `ZakatCard`, `OptionalFeatures`; `UserRead.zakat_enabled`; functions `getOptionalFeatures`, `setOptionalFeatures`, `getZakatSettings`, `saveZakatSettings`, `getZakatCalendar`, `listZakatCards`, `getZakatCard`, `saveZakatCard`, `deleteZakatCard`, `deleteAllZakatData`), `frontend/src/components/Profile.tsx` (render `<OptionalFeatures />` above `<ReminderSetting />`)
- Create: `frontend/src/components/OptionalFeatures.tsx`, `frontend/src/components/zakat/Disclaimer.tsx`
- Test: `frontend/src/components/__tests__/optionalFeatures.test.tsx`

**Interfaces:**
- Produces: `<Disclaimer />` (the verbatim text); `OptionalFeatures` card with the verbatim switch texts and `<Disclaimer />`, a "Switch on"/"Switch off" button, and "Delete my Zakat data" (typed `DELETE` confirmation; says it cannot be undone). Switching invalidates the `me` query so the tab appears/disappears.
- [ ] **Step 1: Failing tests**: shows the verbatim texts and "Switch on" when off; clicking calls `setOptionalFeatures({zakat_manager: true})`; delete button disabled until `DELETE` is typed.
- [ ] **Step 2: Run** `npx vitest run src/components/__tests__/optionalFeatures.test.tsx` → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS; `npx tsc -b --noEmit`.
- [ ] **Step 5: Commit** `feat(zakat): Optional features card in Profile`

### Task 8: Zakat tab (Dashboard empty state + Settings)

**Files:**
- Modify: `frontend/src/App.tsx` (add `{ key: 'zakat', label: 'Zakat', Component: Zakat }` after Investments; filter it out unless `me.zakat_enabled`; a direct visit to `/zakat` when off lands on the dashboard)
- Create: `frontend/src/components/zakat/Zakat.tsx` (section switcher: Dashboard, Settings only), `frontend/src/components/zakat/ZakatDashboard.tsx`, `frontend/src/components/zakat/ZakatSettings.tsx`, `frontend/src/components/zakat/HijriPicker.tsx`
- Test: `frontend/src/components/__tests__/zakatTab.test.tsx`

**Interfaces:**
- Consumes: Task 7 API functions.
- Produces: Dashboard empty state: today's Hijri and Gregorian date, "Set your Zakat date" button (opens Settings) and one-line explanations of hawl and nisab; once an anniversary is set, the next anniversary card (Hijri + Gregorian, "shortened"/"approximate" notes); `<Disclaimer />`. Settings: rule set select (Hanafi, Maliki, Shafi'i, Hanbali, Decide each item myself; a one-line neutral description each), calendar select with local adjustment (−2..+2 days), anniversary picker (month names and day list from `getZakatCalendar`; days 1–30 always offered, note shown when the chosen day doesn't occur), currency, Save, and the delete-all control. No reminders, calculation, distributions or history yet.
- [ ] **Step 1: Failing tests**: tab absent when `zakat_enabled` false and present when true; Settings save sends the chosen values; day 30 chosen in a 29-day year shows the note returned by the server; no "Calculate", "Distributions", "History" or "Reminders" text anywhere in the tab.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (existing card style: `bg-white rounded-xl border border-slate-200 p-4`, dark mode classes as neighbours; phone width). **Step 4: Run** → PASS; tsc.
- [ ] **Step 5: Commit** `feat(zakat): Zakat tab with dashboard and settings`

### Task 9: "Zakat details" in the holding form

**Files:**
- Create: `frontend/src/components/zakat/ZakatCardFields.tsx`
- Modify: `frontend/src/components/Investments.tsx` (add form near :55 and `HoldingSettingsForm` :294)
- Test: `frontend/src/components/__tests__/zakatCardFields.test.tsx`, existing Investments tests

**Interfaces:**
- Consumes: `getZakatCard`, `saveZakatCard`.
- Produces: collapsed "Zakat details (only you see this)" section shown only when `me.zakat_enabled`: usage (Personal use, Investment / held for value, Business / commercial use, Held for resale / trading, Other / not sure), category detail per kind (property and other: Personal residence, Rental property, Held for resale, Investment property, Under construction, Agricultural land, Land for personal use, Other; stored as `detail` residence|rental|resale|investment|under_construction|agricultural|land_personal|other), share %, and for gold (and "other" marked silver): metal, weight (g), purity (24K, 22K, 21K, 18K, other + fraction), jewellery/investment/utensil, weight allowance (None, Stone-studded 2%, Kundan 25%, custom). After the holding saves, the card saves; a card error shows a message and does not undo the holding.
- [ ] **Step 1: Failing tests**: section absent when off (and the form's existing fields/requests identical — regression); present when on; saving a new gold holding then calls `saveZakatCard` with the holding id and fields; card failure leaves the holding saved and shows the message.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** plus all Investments tests → PASS; tsc.
- [ ] **Step 5: Commit** `feat(zakat): private Zakat details in the asset form`

### Task 10: Visit counter exclusion, privacy notice, features board

**Files:**
- Modify: `frontend/src/lib/umami.ts` (+ test), `frontend/src/legal/pages.tsx`, `frontend/src/legal/legal.test.ts`, `frontend/src/components/landing/features.ts`
- Test: `frontend/src/lib/__tests__/umami.test.ts`, `frontend/src/legal/legal.test.ts`

**Interfaces:**
- Produces:
  - Umami tag gains `data-before-send="cpUmamiBeforeSend"` and an inline script before it defining `window.cpUmamiBeforeSend = (type, payload) => (payload && typeof payload.url === 'string' && /^\/zakat(\/|$|\?)/.test(payload.url) ? false : payload)`. First check the live tracker supports it: `curl -s https://countpanda.com/u/script.js | grep -c before-send` ≥ 1; if 0, stop and report.
  - Privacy notice: under "What we keep" an item "Zakat Manager, only if you switch it on: your Zakat settings and anniversary, and the Zakat details you add to your assets (how each is used, your share, weight and purity). Only you can see them; family members, nominees and the CountPanda administrator cannot, and they are not in the family backup. Switching off hides them; you can delete them at any time." Under "Who else can see it": a line that Zakat Manager data is never shown to anyone else. Under "Your browser": Zakat pages are not counted by the visit counter.
  - Features board: `f('zakat', 'experience', B, 'Zakat Manager', 'Optional and free: your Zakat settings, Hijri anniversary and private Zakat details on your assets. More parts are coming.')` (use the same status constant as other built items).
- [ ] **Step 1: Failing tests**: umami tag contains `data-before-send="cpUmamiBeforeSend"` and the inline function returns false for `/zakat`, `/zakat/settings` and the payload for `/zakatx`, `/`; legal test requires "Zakat Manager, only if you switch it on", "not in the family backup", and "not counted by the visit counter", and forbids "scholar" combined with "reviewed"/"checked by".
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(zakat): privacy notice, features board, no visit counts on Zakat pages`

### Task 11: Full suites and local check

- [ ] **Step 1:** Backend full suite (`WW_TEST_DATABASE_URL=... .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`), nothing else running. Expected: all pass except the known pre-existing failures on main (account deletion details test, backup restore into empty org, currency/locale independence check on SEO guides) — list any other failure by name.
- [ ] **Step 2:** Frontend `npx vitest run`, `npx tsc -b --noEmit`, `npm run build` — all green; build contains no Zakat text on public pages except the privacy notice and features board.
- [ ] **Step 3:** `ruff check` on changed backend files.
- [ ] **Step 4:** Commit any fixes; ledger the results.
