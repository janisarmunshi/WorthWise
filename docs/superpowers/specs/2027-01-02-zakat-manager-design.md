# Zakat Manager — design

Date: 2027-01-02. Status: draft for the owner's approval.
Source brief: the owner's "Project: CountPanda – Zakat Manager" brief (pasted in the session), plus the owner's own
three-year Excel calculator (layout and formulas only were read; no figures are used anywhere).

## 1. Intent

Muslim families in India, the UAE and Nigeria use CountPanda to keep their money records. Zakat Manager lets each
adult in such a family work out their own annual Zakat from the records they already keep, save a fixed record of
each year's calculation, track what they have given and what is still owed, and be reminded on their own Hijri
anniversary.

It is free, optional and personal. CountPanda stays a general family finance app: nobody sees Zakat Manager unless
they switch it on themselves, and CountPanda never guesses anyone's religion.

The owner used a spreadsheet for three years (a common Indian layout: one fixed date, everything at market value,
2.5% per line). Zakat Manager should feel familiar to someone coming from that sheet, while fixing what a sheet
cannot do: nisab check, reuse of real records, yearly history, distributions, reminders. The sheet's liabilities
line used −2.75% instead of −2.5% (it under-calculated Zakat whenever debts were entered); the engine must make that
class of mistake impossible: one rate, applied once, to the net figure.

## 2. Goals

1. One switch per person (Profile → Optional features). Off by default. Enforced in the server, not only hidden.
2. Each person keeps a private Zakat card per asset: how it is used, their share, gold/silver weight and purity.
3. Guided yearly calculation that fills itself from CountPanda records, lets the person include/exclude/adjust
   every line, add outside items, choose how debts count, checks nisab, and shows the result in Hijri and
   Gregorian dates.
4. Rule sets per school (Hanafi, Maliki, Shafi'i, Hanbali) plus "decide each item myself", each rule with a
   plain explanation; uncertain items flagged for review; every line can be overridden.
5. Every saved calculation is a fixed record; corrections are new versions that point to the original.
6. Distribution ledger: recipients, payments, receipts, audit trail, outstanding balance per year.
7. Hijri-aware anniversary with Umm al-Qura or a fixed arithmetic calendar, plus a 1–2 day local adjustment;
   reminders 30/14/7/0 days before, by email and the bell, at 09:00 in the person's time zone.
8. History, CSV/Excel export, printable annual statement.

## 3. Non-goals (first version)

- Crop (harvest) Zakat and livestock Zakat. They follow different timing and rates (crops 10/5/7.5% at harvest,
  livestock by head count). First version has a manual "other Zakat due" line in the calculation instead.
- Automatic gold/silver prices. Prices are typed in with their date and source. A free feed can be added later
  after research; it would need a privacy-notice line.
- Sharing Zakat records with family members, accountants or nominees.
- A combined Zakat across several CountPanda organisations (see §6.1).
- WhatsApp reminders (WhatsApp is parked).
- Paying Zakat through CountPanda. It only records payments made elsewhere.

## 4. Anti-goals (failure even if it works)

- Any Zakat wording, menu, card, email or dashboard figure reaching someone who has not switched it on.
- A family member (owner, admin, nominee, support) able to see another person's Zakat data.
- CountPanda presenting a calculation as a religious ruling, or claiming scholar review. The owner decided to
  release with a caveat asking users to check with their local scholar, and never to claim the rules were checked.
- A saved year changing because an asset, price, rate or rule changed later.
- Counting the same money twice (e.g. a fixed deposit as both a bank balance and an investment).
- Made-up prices or exchange rates. Missing values are asked for, never guessed.
- A heavily religious visual theme. Subtle and respectful, in the existing CountPanda look.

## 5. Constraints

- Stack: FastAPI, async SQLAlchemy, Alembic, Postgres with FORCE RLS; React 19 + Vite + Tailwind; tabs in
  `App.tsx` TABS (not react-router). Next migration after `0043_notification_centre`.
- Reuse, do not duplicate: holdings and prices (`services/portfolio.py`, holdings `_summary(as_of)`), account
  balances (`services/balances.py compute_balances_as_of`, with the person's `BalanceView`), deposits, Money lent
  (lending outstanding), loans, card dues (`services/card_dues.py`), rates (`services/rates.py load_rate_book`),
  attachments (`services/attachments.py`), notification queue (`notification_kinds.register`), mailer,
  openpyxl export conventions, `TimeZoneSetting`.
- Privacy pattern: like "Only me" to-dos (`services/todo_access.py`): rows carry household_id + user_id, household RLS
  policy, and app checks `user_id == ctx.user.id`; refuse nominees (their RLS user is the owner!) and acting-as
  support with 404.
- No hard-coded currency, rates, prices, Hijri assumptions or Zakat rules (rules are versioned data).
- Calculation logic lives in backend modules separate from UI; the server recomputes every figure it saves.
- Honesty rule: the privacy notice changes in the same release as any new data handling.
- All automated messages say they are from CountPanda; reminder text is neutral and private.
- Free dependencies only; anything new is named and explained (§11).

## 6. Approaches considered (owner chose A)

- **A. Private Zakat card per person per asset (chosen).** Zakat details live in their own table keyed by
  (asset, person). The asset form shows a "Zakat details" part only to people who switched Zakat on. Two family
  members can each record their own share of the same gold; nobody else sees it; switching off hides it and keeps it.
- **B. Fields on the asset itself.** Simpler, but changes the asset form for everyone, cannot hold two people's
  shares, and reveals to the family who treats what as Zakat wealth. Against the brief.
- **C. Separate Zakat asset list.** Private but double entry; values drift from real records. Brief rules it out.

### 6.1 Scope of a person's Zakat (builder's call recorded here)

Zakat data belongs to **one person in one CountPanda organisation** (household). Calculations pull from that
organisation's records the person can see; assets held elsewhere (another organisation, outside CountPanda) are
added as manual lines. Reason: every table, RLS policy, backup and deletion path in CountPanda is per household;
a cross-organisation Zakat would need a new tenancy model. The switch itself is per person (on `app_user`), so a
person who switches on sees Zakat Manager in each organisation they belong to, with separate records in each.

## 7. Design

### 7.1 Switch (Profile → Optional features)

New card on Profile, "Optional features", above the notification settings:

```
Optional features
┌──────────────────────────────────────────────────────────────┐
│ Zakat Manager                                  [ Switch on ] │
│ Calculate your annual Zakat, record distributions, track     │
│ your remaining balance and manage reminders using the Hijri  │
│ calendar.                                                    │
│ Free for everyone. Only you see it, and only if you switch   │
│ it on. Switching off hides it and keeps your records.        │
└──────────────────────────────────────────────────────────────┘
```

- `app_user.zakat_enabled` (bool, default false) and `zakat_enabled_at`. `PUT /me/optional-features`.
- When off: the Zakat tab, asset "Zakat details", Zakat dashboard cards and Zakat bell messages are absent; every
  `/zakat/*` endpoint answers 404 except reading the switch, switching on, and "delete all my Zakat data".
  Queued Zakat reminders are cancelled at send time (`prepare` re-checks).
- Switching on again restores settings and records.
- "Delete all my Zakat data" (in Zakat Settings, and available when off): typed confirmation, deletes every Zakat
  row and receipt file for this person in this organisation, cancels reminders, leaves one audit row
  ("all Zakat data deleted", no content). Cannot be undone; the UI says so.

### 7.2 Navigation

A "Zakat" tab appears in TABS only when the switch is on (filtered like `hidden`). Sections:
Dashboard · Calculate · Distributions · History · Calendar & reminders · Settings.

Dashboard (first screen):

```
Zakat                                   Today: 12 Rajab 1448 AH · 2 Jan 2027
┌ Next anniversary ─────────┐ ┌ This year ──────────────────────────────┐
│ 5 Sha'ban 1448 AH          │ │ Due         Given        Still to give   │
│ ≈ 24 Jan 2027 (Umm al-Qura)│ │ 12,400 INR  8,000 INR    4,400 INR       │
│ Reminder on 17 Jan         │ │ [█████████░░░░░] 65%                      │
└────────────────────────────┘ │ Calculated 14 Sha'ban 1447 · 3 Feb 2026  │
                               └──────────────────────────────────────────┘
            [ Calculate annual Zakat ]
Zakat calculations may differ according to Islamic scholarly interpretations…
```

(Figures above are invented placeholders.) Empty state for a first-time user: "Set your Zakat date" then
"Calculate annual Zakat", each with one-line explanations of hawl and nisab.

### 7.3 Data model (all new tables: household_id + user_id, FORCE RLS household policy, ww_app SIUD, ww_system
SELECT only where a worker needs it; added to `HOUSEHOLD_SCOPED_TABLES`; `ON DELETE CASCADE` from household)

- **app_user**: `zakat_enabled bool not null default false`, `zakat_enabled_at timestamptz null`.
- **zakat_settings** (unique household_id+user_id): `rule_set` (hanafi|maliki|shafii|hanbali|custom),
  `calendar` (umm_al_qura|tabular), `day_offset` smallint −2..2, `anniversary_month` 1..12 and
  `anniversary_day` 1..30 (the intended Hijri date, never rewritten), `currency` (default the person's default
  currency), `nisab_basis` (gold|silver; default from rule set), `debt_rule` (all|next_12_months|due_now; default
  from rule set), `remind_days` smallint[] subset of {30,14,7,0} (default {7,0}), `remind_email` bool,
  `remind_inapp` bool, `ramadan_reminder` bool (default false), timestamps.
- **zakat_card** (the private per-asset card; unique on (user_id, target)): exactly one of `holding_id`,
  `account_id`, `lending_id` (FKs, `ON DELETE CASCADE`; check constraint "exactly one"). Fields:
  `metal` (gold|silver|null; set on gold holdings and on "other" holdings that are silver, so no new holding kind is
  needed and the asset form is unchanged for everyone else), `usage` (personal|investment|business|resale|other), `detail` (category-specific, e.g. residence|rental|resale|
  investment|under_construction|agricultural|other), `form` (jewellery|investment|utensil for gold/silver),
  `share_pct` numeric(5,2) 0..100 default 100, `ownership` (full|joint|partial, derived label),
  `weight_g` numeric(14,4), `purity` (24K|22K|21K|18K|other + `purity_fraction` numeric(5,4) e.g. 0.9 for utensils),
  `weight_allowance_pct` numeric(5,2) (0, 2 for stone-studded, 25 for kundan, or custom), `treatment_override`
  (include|exclude|null), `not_mine` bool default false, `confirmed_at` (when the person answered "Is this yours?"),
  `note` text, timestamps.
- **zakat_draft** (one per person): the in-progress calculation as JSON, overwritten on each save, deleted when the
  calculation is saved. Lets a person stop and resume.
- **zakat_calculation** (fixed record): `id`, `version` (1,2,…), `amends_id` (FK to the calculation it corrects,
  null for the first), `superseded_by_id`, `status` (final|superseded), `hijri_year`, `hijri_month`, `hijri_day`,
  `gregorian_date`, `calendar`, `day_offset`, `rule_set`, `rule_set_version`, `currency`, `nisab_basis`,
  `gold_price_per_g`, `silver_price_per_g` (24K / pure, used for nisab), `metal_prices` JSONB (confirmed price per
  karat and purity), `price_date`, `price_source` (text the person typed),
  `nisab_grams`, `nisab_threshold`, `meets_nisab`, `total_assets`, `total_liabilities`, `net_wealth`,
  `rate` (numeric, from the rule set), `zakat_due`, `other_zakat_due` (manual crop/livestock line),
  `lines` JSONB (see below), `rates_used` JSONB ({"USD→INR": {"rate":…, "as_of":…, "source":…}}),
  `created_at`, `created_by`. A database trigger rejects any UPDATE except setting `status='superseded'` and
  `superseded_by_id` once, and rejects DELETE except through "delete all my Zakat data".
  Each line: `{source: holding|account|lending|loan|card|manual, source_id, label, category, value_native,
  currency, rate, value, share_pct, allowance_pct, weight_g, purity, treatment: include|exclude, rule_key,
  explanation, overridden: bool}`. Labels are copied at save time so renaming an account later changes nothing.
- **zakat_recipient**: `name`, `kind` (individual|organisation), `category` (one of the eight categories named in
  the Qur'an 9:60, shown with plain-language labels; optional), `country`, `note`, `archived`.
- **zakat_distribution**: `calculation_id` (which year it counts towards; required; defaults to the oldest year with
  something still to give), `recipient_id`, `amount`, `currency`, `rate_to_calc_currency` + `rate_as_of` +
  `rate_source` (recorded, or typed by the person when no rate exists), `amount_in_calc_currency`, `paid_on`
  (Gregorian) with stored `paid_on_hijri` (y/m/d, computed with the person's calendar), `country`, `method`
  (cash|bank|card|wallet|other), `reference`, `note`, `deleted_at` (soft delete), timestamps.
- **zakat_receipt**: like `lending_document`: distribution_id, stored file key (own household folder), name, type,
  size; jpg/png/pdf, 10 MB, up to 5 per payment.
- **zakat_audit** (append-only, private to the person): `entity` (card|settings|calculation|recipient|distribution|
  receipt|all), `entity_id`, `action` (create|update|delete|amend|delete_all), `before` JSONB, `after` JSONB,
  `at`. Not the shared `audit_log`, which family admins can read.

Outstanding per year = `zakat_due + other_zakat_due` of the year's current version − sum of non-deleted
distributions' `amount_in_calc_currency` for that year. When a year is amended, its distributions move to the new
version automatically (they point to the year's chain; the server resolves the current version).

### 7.4 Privacy and access

- Every Zakat endpoint: feature on for `ctx.user`, row `user_id == ctx.user.id`, not a nominee, not acting-as
  support → otherwise 404 (not 403, so existence isn't revealed).
- Prefill uses the person's own view: only projects they can open, accounts visible to them, their `BalanceView`
  (hidden amounts stay hidden), no owner-only shortcuts.
- Zakat tables are **left out of the family backup** (like "Only me" to-do folders); the person's own exports
  (§7.9) are their copy. Account deletion (`forget_person`) deletes the person's Zakat rows and files.
- Receipts are served only through Zakat endpoints with the same checks; file keys never appear in URLs shown to
  others; no public links.
- Reminder text never names amounts or recipients.
- Visit counter: Zakat pages are left out of the Umami visit counts entirely (the tracker's before-send hook drops
  any `/zakat` path), so not even anonymous, aggregate Zakat page views are recorded. Covered by a frontend test.
- Privacy notice (same release as phase 1): a "Zakat Manager (only if you switch it on)" item under what we keep,
  Zakat reminders under why we use it, and a line that it is never shown to family members, nominees or support.
  `LEGAL_UPDATED` bumped. Features board entry.

### 7.5 Hijri calendar service (`app/services/zakat/hijri.py`)

- Umm al-Qura: the free, offline, pure-Python `hijridate` library (MIT; Umm al-Qura tables, about 1343–1500 AH,
  i.e. 1924–2077). Tabular (arithmetic, civil epoch) implemented in the module itself (a few lines, fully tested).
  Confirm the library's licence, range and maintenance at build time before adding it to requirements.
- `to_hijri(date, calendar, offset)`, `to_gregorian(y, m, d, calendar, offset)`, `month_length(y, m, calendar)`,
  `next_occurrence(month, day, after_date, calendar, offset)`.
- Offset: the person's local month starts `offset` days after the chosen calendar (−2..+2); applied consistently in
  both directions.
- Day 30 in a 29-day month: the occurrence falls on day 29 that year; the screen says "30 Sha'ban doesn't occur in
  1449; using 29 Sha'ban". The stored intended day stays 30.
- Outside the library's range: tabular fallback with a visible note. Lunar years are ~354/355 days, so the
  Gregorian date moves ~11 days earlier each year; it is recomputed every year, never stored as a Gregorian rule.
- The server supplies every Hijri date the screens show (so app and reminders agree). The Hijri date picker is
  day/month/year selects driven by `month_length` from the server.

### 7.6 Rule sets (`app/services/zakat/rules.py`) and engine (`engine.py`)

Rule sets are versioned data, not code branches: for each category key a treatment (include|exclude|review),
a factor where relevant, and a one-paragraph explanation. `rule_set_version` is stored on every calculation.

Category keys (first version): cash, bank, deposit, money_lent_recoverable, money_lent_doubtful, gold_jewellery,
gold_investment, silver_jewellery, silver_investment, silver_utensil, precious_stones, shares_trading,
shares_long_term, funds, retirement (provident fund), bonds, insurance_paid_up, chit_fund, property_residence,
property_rental, property_resale, property_investment, property_under_construction, land_personal,
land_agricultural, land_investment, land_resale, vehicle_personal, business_stock, business_dead_stock
(at scrap value), business_receivables, partnership_share, other_asset; liabilities: card_due, bills_due,
short_term_debt, long_term_loan, business_payables, business_bad_debts, tax_payable.

Contested items, where rule sets differ or the engine flags "review": gold and silver jewellery for personal use,
long-term shares (full market value or a zakatable portion), money lent (yearly if recoverable, on receipt if
doubtful), debts (which schools deduct, against what, and how much of a long-term loan), nisab basis (gold 85 g or
silver 595 g by default; values held in the rule set), rental property (property excluded, income counted once
through the bank balance), property under construction, insurance and provident fund. The exact default per school
and its explanation text are written during the build from published sources listed in the rule file, and shown
to the owner in the plan before phase 2 ships. Everything uncertain defaults to "review", never silently included
or excluded.

Engine (pure functions, no database):
1. For each line: `value = value_native × rate × share_pct/100`; gold/silver:
   `weight_g × (1 − allowance_pct/100) × purity_fraction × price_per_g` when weight is given, else the valuation.
2. Treatment: card override → rule set → "review" (a review line blocks saving until the person decides).
3. `total_assets = Σ included asset lines`; `total_liabilities = Σ included liability lines` after the debt rule
   (all / next 12 months of instalments / due now); `net_wealth = max(0, total_assets − total_liabilities)`.
4. `nisab_threshold = nisab_grams × price_per_g` of the chosen metal; `meets_nisab = net_wealth ≥ threshold`.
5. `zakat_due = net_wealth × rate` if meets_nisab else 0 (rate from the rule set, 2.5%); one rate applied once to
   the net figure, never per line with a separate liability rate.
6. Money uses Decimal throughout; rounding only for display, to the currency's minor unit.

### 7.7 Calculation flow (Calculate tab, 5 steps, resumable via zakat_draft)

1. **Date**: anniversary (Hijri, with Gregorian shown), or a chosen date; quick picks "my anniversary", "today",
   "1 Ramadan". First-time users set their anniversary here (with a line explaining hawl: wealth held for a lunar
   year; the anniversary is the day they first had nisab, or a fixed date they choose).
1b. **Metal prices** (before assets, because they value the metal lines; owner's decision): the person types the
   24K gold and pure silver price per gram in the calculation currency, with date and source. Then, for **each
   karat they actually hold** (24K, 22K, 21K, 18K, other) and each silver purity, the screen shows the price per gram
   worked out as `24K price × purity_fraction` (22K = 22/24, 18K = 18/24, utensils 0.9) and asks them to **confirm or
   change it**, because jewellers often quote a separate 22K or 18K rate. Saving waits until every karat in use is
   confirmed. The confirmed per-karat prices are stored in the fixed record (`metal_prices` JSONB:
   `{"gold": {"24K": {...}, "22K": {"price": …, "worked_out": …, "confirmed": true}}, "silver": {...}}`) and the
   nisab uses the 24K gold or pure silver price. A metal line without a weight uses the holding's own valuation as
   of the date instead. No price is ever filled in by CountPanda in this version.
2. **Assets**: list filled from records as of the calculation date (Gregorian equivalent), grouped like the owner's
   sheet (Gold · Silver · Cash and bank · Money lent · Investments · Property and land · Business · Other). Each line
   shows value, share, treatment and a "why" link; tick to include, edit value for this calculation, open its card.
   **Is this yours?** (owner's decision): the first time an item with no card appears in a person's calculation it
   is marked "Is this yours?" with their share (yes, all of it / yes, part of it: __% / no, not mine). Saving waits
   until every such item is answered. The answer is saved on the person's private card (`share_pct`, or
   `treatment_override = exclude` with `not_mine = true`), so later years only ask about new items. Cards can be
   changed any time from the list. This is what stops two family members counting the same family money twice.
   Sources: bank/cash/wallet accounts only (kind in details), so holding ledgers, loan and lending accounts never
   appear as cash (no double counting); holdings via the holdings summary as of the date; deposits via the deposit
   summary; Money lent outstanding. "Add an item" for anything outside CountPanda.
3. **Debts**: card dues as of the date, loan balances (with the debt rule applied and the alternative shown),
   bills due, tax payable, business payables, manual lines.
4. **Nisab**: metal basis (default from rule set); the threshold is shown using the prices from step 1b.
5. **Review and save**: totals, nisab met or not, rate, Zakat due, "other Zakat due" (crops/livestock, manual),
   both dates, the disclaimer; confirm → server recomputes and saves the fixed record.

Missing exchange rate for any line → the person types the rate (recorded as "entered by you").
One calculation chain per Hijri year per person (unique on user, household, hijri_year for version 1); saving a
second calculation for a year that already has one is only possible as a correction. This keeps "the year" the key
for History, Distributions and outstanding balances.
Correcting a saved year: "Correct this calculation" opens a copy as a draft; saving creates version n+1 with
`amends_id`, marks the old one superseded, and keeps both visible in History.

### 7.8 Distributions

Tab lists payments for the selected year with totals (due, given, still to give, % given). Add payment: recipient
(pick or create), amount, currency, date (Hijri shown), country, method, reference, note, receipts. Edits and
deletes are recorded in zakat_audit with before/after; deletion is soft, with confirmation. Only payments recorded
here count as Zakat; nothing is pulled from ordinary spending or charity entries. Payments in another currency are
converted at the payment date's rate (recorded) into the year's currency.

### 7.9 History and exports

- History: one row per year (current version): Hijri year, dates, due, given, still to give, status; opening a year
  shows the fixed record exactly as saved, with earlier versions listed.
- Exports follow existing conventions: CSV (via `csv_safe`) and Excel (openpyxl) of history, a year's lines, and
  its payments; a printable annual statement page (browser print to PDF, as elsewhere in CountPanda).

### 7.10 Reminders (notification kind `zakat_anniversary`)

- Registered in `notification_kinds` with channels email and inapp (the bell).
- `produce(now)`: reads `zakat_settings` (ww_system SELECT on zakat_settings and the two app_user columns) for
  people with the switch on and an anniversary; for each, computes in their time zone (`app_user.time_zone`,
  default UTC) the next occurrence and the reminder days; at 09:00 local on a reminder day, queues one row per
  channel. Dedupe key `zakat:{user}:{household}:{hijri_year}:{days_before}:{channel}` (idempotent across restarts).
- `prepare`: re-checks switch on, settings still give the same date and day, channel still wanted; otherwise cancel.
- Optional Ramadan reminder: 7 days before 1 Ramadan in the person's calendar; dedupe `zakat_ramadan:{user}:
  {household}:{hijri_year}:{channel}`.
- Text: subject "Your annual Zakat review is approaching"; body "Your selected annual Zakat date is approaching
  (5 Sha'ban 1448 AH, about 24 Jan 2027). Review your financial assets, liabilities and previous distribution
  records before completing your next calculation." plus the standard CountPanda footer and a link to change
  reminders. No amounts, no recipients.

### 7.11 Asset form

When the switch is on, the holding add/edit form gets a collapsed "Zakat details (only you see this)" part: usage,
category detail, share, and for gold/silver weight, purity, jewellery/investment/utensil and weight allowance.
Saving the asset saves the card through its own endpoint; a card failure never blocks saving the asset. When the
switch is off the form is unchanged (regression tests). Accounts and Money lent get their card (share, include or
not) from the calculation's asset list rather than changing their forms.

### 7.12 Disclaimer (shown on dashboard, calculation review, statement and the switch card)

"Zakat calculations may differ according to Islamic scholarly interpretations. CountPanda provides a financial
calculation and recordkeeping tool, not a religious ruling. Please check your calculation with your local scholar."

## 8. Releases (each built, tested and released on its own, with the owner's yes)

1. **Foundation**: switch, Optional features card, Zakat tab shell with Settings (rule set, calendar, offset,
   anniversary with Hijri picker, currency), zakat_settings, zakat_card + asset form part, zakat_audit, access
   checks, Hijri service, privacy notice, delete-all.
2. **Calculation**: rule sets + engine, prefill, debts, nisab, drafts, fixed records, amendments, dashboard figures.
3. **Distributions**: recipients, payments, receipts, audit, outstanding per year.
4. **Reminders**: notification kind, reminder settings, Ramadan option, time-zone checks.
5. **History and exports**: history screen, CSV/Excel, printable statement; security and regression sweep.

## 9. Testing (in addition to the usual suites)

- Engine: table tests per rule set for every category; the owner's-sheet layout reproduced with invented numbers
  (and a test that liabilities reduce Zakat by exactly 2.5% of their value); nisab edge (exactly at threshold);
  Decimal rounding; share and allowance maths; multi-currency with recorded rates; missing rate refused.
- Hijri: known Umm al-Qura conversions, tabular conversions, offset ±2, day-30 handling, next occurrence across
  year ends, library range fallback.
- Access: other member, owner, admin, nominee (owner GUC), acting-as support, feature off → 404 on every endpoint;
  prefill never shows hidden amounts or projects the person can't open.
- Fixed records: later asset/price/rate/rule changes leave saved years identical; trigger rejects updates.
- Reminders: produce idempotent, local 09:00, switch off cancels, settings change cancels stale rows.
- Regression: asset form and holdings APIs unchanged with the switch off; family backup excludes Zakat tables.
- Frontend: tab hidden when off, form part hidden when off, phone layouts.

## 10. Left to the builder

Exact screen layouts within the existing design system; component split; wording of explanations (plain, short);
rule-file contents per school with sources (owner sees them before phase 2 ships); index choices; how the Hijri
picker looks.

## 11. External dependencies

- `hijridate` (Python, MIT, offline, no network calls) for Umm al-Qura. No other new dependency; no paid or external
  service. Gold/silver prices stay manual in this version.
