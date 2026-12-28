# Reminders to people who owe you — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One reminder system for everyone who owes the owner (rent, customers, loans): per-account setup, levels that climb with lateness and can be held, raised or paused, the owner's own email wording, sent through the notification queue.

**Architecture:** A `debtor` row (one per receivable account) holds contacts, consent, stops and controls; a `debt_reminder_settings` row per organisation holds level timing and wording. A pure lateness module turns an account's charges and payments (or a loan) into the oldest unpaid charge; a pure schedule function decides whether a reminder goes today and at which level; a new queue kind `debt_reminder` (rank 1) replaces `lending_reminder`. Loans' contacts move onto their account's `debtor` row in the migration.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, Postgres with FORCE row-level security (`ww_app` RLS role, `ww_system` read-only BYPASSRLS); React + TypeScript + TanStack Query; pytest, vitest.

**Spec:** `docs/superpowers/specs/2026-12-28-debt-reminders-design.md` (read its "Settled after the builder check" and "Owner's answers" sections: they override the body where they differ).

## Global Constraints

- Nothing is ever sent unless the account's setup is switched on.
- Every automated message ends with the stop link and the footer `Automated message from countpanda.com, sent for {name}` (the loan footer already live: `lending_reminders.auto_footer`). The owner's wording can never remove them.
- Placeholders, exact: `{name}`, `{amount owed}`, `{oldest date}`, `{days late}`, `{due date}`, `{interest rate}`, `{your name}`. `{interest rate}` and `{due date}` render as empty text where they don't apply.
- Default levels: 0 Heads-up (3 days before due, and on the due day, at most 2); 1 Friendly (1 day late, every 7 days); 2 Firmer (15 days late, every 5 days); 3 Final (30 days late, every 3 days, at most 4).
- Level used = climbed level from the oldest unpaid charge; if hold is on, never above the level at the moment hold was set; then raised to the owner's raised level if that is higher. The level can go down when a part payment clears the oldest charge.
- Final's limit counts per oldest unpaid charge (its due date); when reached, nothing more goes until that charge is paid; the person who set it up is told once in their morning email.
- One reminder per account per day; the household's existing daily email cap still applies; sent at 09:00 in the sender's time zone.
- Loan amount = lent − repaid − written off (`lending_reminders.owed_for`); no interest added.
- Only posted, non-deleted entries dated today or earlier count; on the receivable, an increase is a charge and a decrease a payment; amounts in the account's currency (household base currency when the account has none); hidden parts count in full and are never itemised.
- Opening balance is a charge dated `owed_since` (default: the account's created date).
- Heads-up only when nothing is late. Loans with no due date get nothing.
- A restored backup brings setups back switched off.
- Wording is plain text; anything link-like in the owner's text is removed (`lending_reminders._URLISH`).
- Who: set up/switch/hold/raise/pause on a non-loan account needs `account.manage` and full amounts in every project the account can be used in; on a loan, `transaction.create` and write access to the loan's project (today's rule). Editing levels and wording needs `account.manage`.
- Privacy text in `frontend/src/legal/pages.tsx` changes in this release; leave `UPDATED` alone until merge.
- New tables: FORCE RLS, `ww_app` SELECT/INSERT/UPDATE/DELETE, `ww_system` SELECT only.

## Review Focus

1. A tenant who pays part (January cleared, February 20 days late) → the level drops to Firmer for February and Final's count starts fresh (Task 2 `test_part_payment_lowers_the_level`).
2. A loan whose six weekly overdue reminders all went before the upgrade → nothing more is sent after it (Task 1 `test_finished_loans_move_over_ended`, Task 6 `test_ended_loan_stays_quiet`).
3. Hold set at level 1, the debt ages past 30 days → still level 1 wording, still every 7 days (Task 2 `test_hold_keeps_the_level`).
4. A stop link from an email sent before the upgrade → still stops the reminders (Task 5 `test_old_loan_link_still_stops`).
5. A receivable with hidden splits → the email names the whole amount and nothing else about the entries (Task 6 `test_hidden_split_counts_in_full_and_is_not_itemised`).

---

### Task 1: Tables, models and moving loan contacts

**Files:**
- Create: `backend/migrations/versions/0042_debt_reminders.py`, `backend/app/models/debtor.py`
- Modify: `backend/app/models/lending.py`, `backend/app/models/__init__.py`, `backend/app/db/rls.py` (tenant table list)
- Test: `backend/tests/integration/test_migrations.py`

**Interfaces:**
- Produces: `Debtor` model (table `debtor`): `id, household_id, account_id (unique, FK account ON DELETE CASCADE), name String(200), email String(320)|None, phone String(20)|None, whatsapp_consent_at|None, stops JSONB default {}, link_version int default 0, enabled bool default false, term_days int default 0, owed_since date|None, hold_level smallint|None, raised_level smallint|None, paused_until date|None, ended_for date|None, ended_noted bool default false, set_up_by FK app_user SET NULL|None, created_at, updated_at`.
  `hold_level` is the level frozen when hold was switched on (None = no hold).
- Produces: `DebtReminderSettings` model (table `debt_reminder_settings`): `household_id` primary key (FK household CASCADE), `levels JSONB` (list of 4 dicts `{start_days, every_days, max_count, subject, body}`; level 0 `start_days` = days before due, others = days late; `null` means default), `heads_up bool default true`, `updated_at`.
- Lending loses `contact_phone, contact_email, stops, borrower_link_version, whatsapp_consent_at`; `reminder_mode` keeps values `off|manual` only (`auto` moves to `debtor.enabled`).

- [ ] **Step 1: Write the failing test** `test_debt_reminders_upgrade_and_downgrade` in `test_migrations.py`, seeded at 0041 with:
  - an auto loan with email, phone, WhatsApp agreement and one stop;
  - a manual loan with an email;
  - an off loan with no contacts;
  - an auto loan whose notification history holds `overdue` stages 1–6 all `sent` for its due date.

  After upgrade to `0042_debt_reminders`:
  - `debtor` has 3 rows. The auto loan's row has `enabled` true with its contacts, stop and link version, and `name` = loan person. The manual loan's row has `enabled` false. The finished loan's row has `ended_for` = its due date and `enabled` true.
  - `lending.reminder_mode` is `manual` for the auto loans.
  - FORCE RLS is on `debtor`, `debt_reminder_settings` and `lending`.
  - `ww_app` has DELETE/INSERT/SELECT/UPDATE on both new tables; `ww_system` has SELECT only.

  After downgrade to 0041: the loan columns hold the same values again, the auto loans have `reminder_mode` `auto`, and both tables are gone. Upgrade again reaches head.
  Also add `test_finished_loans_move_over_ended` (the finished loan alone; `ended_for` set, `ended_noted` true so no morning note is sent for pre-upgrade endings).
- [ ] **Step 2: Run** `pytest tests/integration/test_migrations.py -k debt_reminders` — Expected: FAIL (revision not found).
- [ ] **Step 3: Implement** the migration and models.
  - The migration lifts FORCE on the tables it reads or writes and puts it back in the same transaction (the 0040 pattern).
  - The policy is the household tenant policy used for `notification`.
  - Add `debtor` and `debt_reminder_settings` to the tenant table list in `rls.py`.
- [ ] **Step 4: Run** the same — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): debtor and reminder settings tables; loan contacts move onto them`

### Task 2: Lateness and the schedule (pure)

**Files:**
- Create: `backend/app/services/debt_schedule.py`
- Test: `backend/tests/test_debt_schedule.py` (unit, no database)

**Interfaces:**
- Produces:
  - `Charge(on: date, amount: Decimal)`
  - `Debt(owed: Decimal, due_on: date | None, currency: str)` — `due_on` is the oldest unpaid charge's due date
  - `Level(number: int, start_days: int, every_days: int | None, max_count: int | None)`
  - `DEFAULT_LEVELS: tuple[Level, ...]`
- Produces: `oldest_unpaid(charges: list[Charge], paid: Decimal, term_days: int) -> tuple[Decimal, date | None]` — FIFO: payments clear the oldest charges first; returns `(owed, due date of the oldest charge still not fully paid)`.
- Produces: `Step(level: int, n: int)` and `next_step(debt: Debt, today: date, levels: tuple[Level, ...], heads_up: bool, hold_level: int | None, raised_level: int | None, paused_until: date | None, ended_for: date | None, sent: list[tuple[date, int, date]]) -> Step | None`
  - `sent` holds `(sent_on, level, for_due_on)` for this account's reminders actually sent.
  - `n` = how many reminders at this level have already gone for this `due_on`, plus 1.
  - Returns None when nothing goes today.
- Produces: `climbed_level(days_late: int, levels) -> int | None` and `final_reached(debt, levels, sent) -> bool`.

- [ ] **Step 1: Write the failing tests**, each asserting `next_step` or `oldest_unpaid` with the default levels:
  - `test_fifo_payment_clears_oldest_first`: charges 1 Jan 100, 1 Feb 100, paid 150, term 5 → `(50, 6 Feb)`
  - `test_opening_balance_is_oldest`: an opening charge on `owed_since` comes first
  - `test_heads_up_three_days_before_and_on_the_day`: due 20 Dec → Step(0,1) on 17 Dec, Step(0,2) on 20 Dec, None on 18 Dec
  - `test_no_heads_up_when_switched_off`
  - `test_friendly_from_day_one_every_seven`: due 1 Dec → Step(1,1) on 2 Dec, None on 8 Dec, Step(1,2) on 9 Dec
  - `test_firmer_at_fifteen_goes_the_day_it_begins`: last Friendly on 14 Dec (13 late), due 1 Dec → Step(2,1) on 16 Dec
  - `test_final_stops_after_four`: four level-3 sends for this due date → None, and `final_reached` is True
  - `test_part_payment_lowers_the_level`: the oldest due date moves to one 20 days late → Step(2,1); Final count for the new due date is 0
  - `test_hold_keeps_the_level`: hold_level 1, 40 days late → Step(1, …) every 7 days only
  - `test_raise_goes_above_climbed`: raised_level 3 at 2 days late → Step(3,1)
  - `test_pause_until`: nothing before `paused_until`; the next step on that day
  - `test_one_a_day`: something was sent today → None
  - `test_nothing_when_paid_or_no_due_date`: owed ≤ 0, or `due_on` None → None
  - `test_ended_for_this_due_date`: `ended_for == due_on` → None
- [ ] **Step 2: Run** `pytest tests/test_debt_schedule.py` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement.**
  - Repeat counts from the last reminder actually sent, of any level, for this account.
  - A new level's first reminder goes on the day the level begins, as long as nothing was sent that day.
- [ ] **Step 4: Run** the same — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): lateness and reminder schedule`

### Task 3: Settings and wording

**Files:**
- Create: `backend/app/services/debt_wording.py`, `backend/app/api/v1/debt_reminders.py`, `backend/app/schemas/debt_reminders.py`
- Modify: `backend/app/api/v1/router.py`
- Test: `backend/tests/test_debt_wording.py`, `backend/tests/integration/test_debt_settings.py`

**Interfaces:**
- Consumes: `DEFAULT_LEVELS` (Task 2), `DebtReminderSettings` (Task 1).
- Produces: `DEFAULT_WORDING: dict[int, tuple[str, str]]`, a polite subject and body for levels 0–3. The text reads naturally for rent, customers and loans, uses `{due date}` and `{interest rate}` only in lines that still read well when they are blank, and contains no links.
- Produces: `render(subject: str, body: str, values: Values) -> tuple[str, str]`, where `Values(name, amount_owed, oldest_date, days_late, due_date, interest_rate, your_name)`.
  - Placeholders are replaced.
  - A line that becomes empty after replacement is dropped.
  - Link-like text (`_URLISH`) is removed.
  - Unknown `{...}` text is left as typed.
- Produces: `email_text(subject, body, footer: str, stop_link: str) -> tuple[str, str]`, which appends `\n\n--\nStop these reminders: {stop_link}\n{footer}`. This matches the line order of the live loan footer.
- Produces: `async load_settings(session, household_id) -> tuple[tuple[Level, ...], bool, dict[int, tuple[str, str]]]`. Missing pieces fall back to the defaults.
- Produces routes:
  - `GET /debt-reminders/settings` (anyone with `account.manage` or `transaction.create`)
  - `PUT /debt-reminders/settings` (`account.manage`). Validation:
    - `start_days` 0–365
    - `every_days` 1–90
    - `max_count` 1–20 or null
    - each level's `start_days` greater than the previous level's (levels 1–3)
    - subject ≤ 150 characters, body ≤ 4000
    - a validation failure answers 422
  - `POST /debt-reminders/preview` with `{level, subject, body}` returns the rendered email with sample values.

- [ ] **Step 1: Write the failing tests:**
  - Unit tests:
    - `test_placeholders_filled`
    - `test_blank_interest_line_dropped`
    - `test_links_removed_from_owner_text`
    - `test_footer_and_stop_link_always_added` (assert the body ends with the footer)
    - `test_defaults_read_without_interest`
  - Integration tests:
    - `test_settings_default_then_saved`
    - `test_settings_need_account_manage` (403)
    - `test_levels_must_climb` (422)
    - `test_preview_uses_sample_values`
- [ ] **Step 2: Run** them — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): reminder levels and the owner's wording`

### Task 4: Setup on an account

**Files:**
- Create: `backend/app/services/debt_accounts.py`
- Modify: `backend/app/api/v1/debt_reminders.py`, `backend/app/schemas/debt_reminders.py`
- Test: `backend/tests/integration/test_debt_setup.py`

**Interfaces:**
- Consumes: Task 1 models; Task 2 `oldest_unpaid`, `next_step`; `balances` helpers for posted, non-deleted lines; `hidden_amounts` to count hidden parts in full.
- Produces: `async account_debt(session, household_id, account: Account, debtor: Debtor, today: date) -> Debt`.
  - Loan accounts use the loan's `due_on` and `owed_for`.
  - Other accounts use ledger charges (increases) and payments (decreases) on the account, posted and not deleted, dated on or before `today`, including hidden parts, plus the opening balance as a charge on `owed_since` (or the account's created date).
- Produces: `async is_receivable(session, account) -> bool`: true when the account is active and sits under the account coded `1300`.
- Produces routes:
  - `GET /accounts/{id}/reminders` returns `DebtorRead`:
    - `name, email, phone, whatsapp_agreed, enabled, term_days, owed_since`
    - `hold` (bool), `raised_level, paused_until`
    - `level` and `why` (for example `"oldest unpaid: 1 Nov 2026, 27 days late"`)
    - `next_on`, `ended`, `stopped`, `owed`, `currency`
    - `history` (sent reminders, newest first, at most 50)
    - It answers 404 when the account is not a receivable or the caller can't see it.
  - `PUT /accounts/{id}/reminders` accepts `DebtorIn`. A new email or phone resets the WhatsApp agreement and raises `link_version`, as loans do today. Setting `hold` true stores the current level in `hold_level`. `set_up_by` becomes the caller when they switch it on.

- [ ] **Step 1: Write the failing tests:**
  - `test_setup_on_a_rent_account_shows_level_and_next_date`: rent of 100 posted on 1 Nov, term 5, today 3 Dec, gives level 2 with why "oldest unpaid: 6 Nov 2026, 27 days late"
  - `test_not_a_receivable_is_404`
  - `test_needs_account_manage_and_full_amounts` (a member without full amounts in one of the account's projects gets 403)
  - `test_new_email_resets_whatsapp_and_link`
  - `test_hold_stores_the_level`
  - `test_opening_balance_uses_owed_since`
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): reminder setup on receivable accounts`

### Task 5: Loans read and write the setup; the stop page

**Files:**
- Modify: `backend/app/api/v1/lendings.py`, `backend/app/schemas/lending.py`, `backend/app/api/v1/borrower.py`, `backend/app/services/lending_reminders.py` (token helpers, `lender_for`, `is_stopped` move to read a `Debtor`)
- Test: `backend/tests/integration/test_lending_contacts.py`, `test_borrower_link.py`, `test_lending_schedule.py` (adapt)

**Interfaces:**
- Consumes: `Debtor` (Task 1); `account_debt`, `next_step` (Tasks 2 and 4).
- Produces:
  - The loan API keeps its fields. `contact_email`, `contact_phone` and `whatsapp_agreed` read and write the loan account's `Debtor`, creating it on first use.
  - `reminder_mode` reads as `auto` when `debtor.enabled`, otherwise the stored `off|manual`; writing `auto` sets `enabled` and stores `manual`.
  - `next_reminder_on` comes from `next_step` over the coming 60 days.
- Produces stop links:
  - `borrower_token(subject_id, version)` stays for loans: the same MAC label, so old links verify.
  - Non-loan debtors use the label `countpanda-debtor-link` over the debtor id.
  - `find_by_token(token) -> Debtor | None` accepts both kinds.
  - The `/borrower/{token}` page and its stop/WhatsApp actions work on a `Debtor`. A non-loan page shows the debtor's name and the sender, never the account name.
- The manual "prepare a reminder" keeps working from the `Debtor` contacts.

- [ ] **Step 1: Write the failing tests:**
  - `test_old_loan_link_still_stops`: build a token with the pre-upgrade loan formula, stop through `/borrower/{token}/stop`, and assert the loan's debtor `stops` holds the email
  - `test_rent_account_link_stops`
  - `test_loan_api_contacts_live_on_the_setup`
  - `test_auto_mode_is_the_setup_switch`
  - `test_manual_prepare_uses_setup_contacts`
  Then adapt the existing loan contact and link tests to read the `Debtor`.
- [ ] **Step 2: Run** — Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the three test files — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): loans keep their contacts and links on the reminder setup`

### Task 6: The sender on the queue

**Files:**
- Create: `backend/app/services/debt_reminders.py`
- Modify: `backend/app/services/notification_kinds.py`, `backend/app/services/lending_reminders.py` (remove `produce`/`prepare` and the queue kind; keep `KIND` for history and `purge_old_records`), `backend/app/api/v1/lendings.py` (history reads both kinds)
- Test: `backend/tests/integration/test_debt_reminders.py`; retire the automatic-send tests in `test_lending_schedule.py`, keeping the ones about history and next date (moved to the new rules)

**Interfaces:**
- Consumes: Tasks 2–5.
- Produces:
  - `KIND = "debt_reminder"`
  - `dedupe_key(debtor_id, due_on: date, level: int, n: int, channel: str) -> str` giving `debt:{debtor_id}:{due_on}:{level}:{n}:{channel}`
  - `produce(now) -> int` and `prepare(session, row, now) -> Outgoing | None`
  - Registered with `rank=1`, `purge=lending_reminders.purge_old_records`; `lending_reminder` is no longer registered.
- What `produce` does:
  - For each switched-on, not stopped, not paused debtor, it calls `next_step` at 09:00 in the sender's time zone. The `sent` list is built from this account's `sent`/`sending` rows of both `debt_reminder` and `lending_reminder` kinds (for loans, the old rows count).
  - It queues email, and WhatsApp when ready and agreed, with the fixed template `debt_level_{n}`.
  - It applies the household daily email cap (today's `_emails_today` rule, counting both kinds).
  - When `final_reached` happens for the first time, it sets `ended_for` and leaves `ended_noted` false.
- What `prepare` does: it re-checks everything at send time and cancels the row when any of these hold:
  - the setup is off, paused or stopped;
  - owed is 0 or less;
  - the step is no longer today's step for that due date and level;
  - the contact is missing;
  - the sender doesn't resolve.
- The email:
  - It comes from `"{sender} via CountPanda"` with reply-to the sender's email.
  - Its text is `email_text(render(...))` built from the organisation's wording.
  - The footer is `Automated message from countpanda.com, sent for {sender}`.

- [ ] **Step 1: Write the failing tests:**
  - `test_rent_reminder_goes_at_nine_with_footer_and_stop_link`
  - `test_nothing_when_switched_off`
  - `test_nothing_after_stop`
  - `test_paid_between_queue_and_send_sends_nothing`
  - `test_ended_loan_stays_quiet` (a loan migrated with `ended_for`)
  - `test_loan_history_counts_old_sends` (a `lending_reminder` row sent today, so no `debt_reminder` today)
  - `test_hidden_split_counts_in_full_and_is_not_itemised`: the rent line has a hidden part; the email amount = visible + hidden; the body has no memo, project or account name
  - `test_final_limit_sets_ended_once`
  - `test_daily_cap_counts_both_kinds`
  - `test_debt_reminders_go_before_todo_alerts`
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/integration/test_debt_reminders.py`, `test_lending_schedule.py` and `test_notifications.py` — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): reminders to people who owe you go through the queue`

### Task 7: Morning note, backups, retention

**Files:**
- Modify: `backend/app/services/reminders.py`, `backend/app/services/backup.py`
- Test: `backend/tests/integration/test_reminders.py` (or the morning-email test file in use), `test_backup_restore.py`

**Interfaces:**
- Consumes: `Debtor.ended_for`, `ended_noted`.
- Morning email: for the person in `set_up_by` (or the first owner when that person is gone), add one line `Reminders to {name} have ended: the final reminders went and {amount owed} is still owed.` Set `ended_noted` true once it is sent.
- Backup:
  - Export `debtor` and `debt_reminder_settings`.
  - Export `debt_reminder` notification history (`sent`/`failed`, with `sending` exported as `sent`) the same way as the money-lent history, with `user_id`/`to_address` set to None.
  - On restore, every debtor comes back with `enabled` false, `set_up_by` None, `account_id` remapped, and history keys rebuilt.
- Retention: `debt_reminder` rows go after 13 months through the existing `purge_old`. Nothing new is needed; add a test that proves it.

- [ ] **Step 1: Write the failing tests:**
  - `test_morning_email_says_reminders_ended_once`
  - `test_backup_keeps_setups_switched_off_on_restore`
  - `test_backup_keeps_debt_reminder_history_without_addresses`
  - `test_debt_reminder_rows_purged_after_13_months`
- [ ] **Step 2: Run** — Expected: FAIL (except the purge test, which should pass at once; if it does, keep it as a guard and say so in the ledger).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `feat(debt): ended note in the morning email; setups in backups, restored switched off`

### Task 8: Screens

**Files:**
- Create: `frontend/src/components/DebtorPanel.tsx`, `frontend/src/components/DebtReminderLevels.tsx`, `frontend/src/lib/debt.ts`
- Modify: `frontend/src/lib/api.ts`, `frontend/src/components/Accounts.tsx` (panel on receivable accounts; "Reminder levels" entry for `account.manage`), `frontend/src/components/MoneyLent.tsx` (today's reminder controls replaced by `DebtorPanel` for the loan's account), `frontend/src/components/BorrowerPage.tsx` (works for any debtor)
- Test: `frontend/src/components/__tests__/debtorPanel.test.tsx`, `debtReminderLevels.test.tsx`

**Interfaces:**
- Consumes the routes from Tasks 3–5: `wwApi.debtSettings()`, `wwApi.saveDebtSettings(body)`, `wwApi.previewDebtEmail(body)`, `wwApi.accountReminders(accountId)`, `wwApi.saveAccountReminders(accountId, body)`.
- `DebtorPanel({ accountId })` shows:
  - fields for name, email, WhatsApp number, the switch, payment term and "owed since" (only when the account has an opening balance);
  - the line `Level {n}: {why}` and `Next reminder {date}` (or `Reminders have ended` / `Stopped by {name}`);
  - Hold, "Raise to level", "Pause until" and the history list.
  - WhatsApp controls appear only when WhatsApp is available.
- `DebtReminderLevels` is a table of the 4 levels (start, repeat, at most) plus the heads-up switch, and a subject/body editor per level with a placeholder list and a live preview from `previewDebtEmail`. The footer and stop line show greyed, as they can't be edited.

- [ ] **Step 1: Write the failing tests:**
  - 'shows the level and why'
  - 'saves the switch and term'
  - 'hold and raise are sent'
  - 'WhatsApp hidden when not available'
  - 'loan screen shows the same panel'
  - 'levels editor saves timing'
  - 'preview shows the fixed footer'
  - 'server 422 is shown'
- [ ] **Step 2: Run** `npx vitest run <the two files>` — Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the two files, the existing MoneyLent and Borrower tests, and `npx tsc -b --noEmit` — Expected: PASS, tsc clean.
- [ ] **Step 5: Commit** `feat(web): reminders panel on accounts and loans; reminder levels editor`

### Task 9: Privacy notice

**Files:**
- Modify: `frontend/src/legal/pages.tsx`, `frontend/src/legal/legal.test.ts`

Wording (exact):
- In "what we keep", a new bullet: `People who owe you. For an account you choose to send reminders from: the person's name, email and WhatsApp number, whether they agreed to WhatsApp, and when they asked to stop.`
- The "Notifications sent" bullet becomes: `A record of each to-do alert, subscription alert and automatic reminder to someone who owes you: what it was about, when, and the email address or number it went to, never the message itself. Kept for 13 months.`
- In the list of emails you can turn on or off, the loan item becomes `reminders to people who owe you (rent, customers, loans), only for accounts you switch on, which go out in your name`.

- [ ] **Step 1: Write the failing test.** The privacy page contains `People who owe you.`, `automatic reminder to someone who owes you:` and `only for accounts you switch on`.
- [ ] **Step 2: Run** `npx vitest run src/legal` — Expected: FAIL.
- [ ] **Step 3: Implement.** Leave `UPDATED` alone.
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `docs(privacy): reminders to people who owe you`

---

## Finish

- **Suites:** both full suites green. The backend suite runs in one sitting with the PC kept awake. `npx tsc -b --noEmit` is clean and `npm run build` succeeds.
- **Final review:** one whole-branch review on the most capable model, covering money, privacy and messaging.
- **Rehearsal** on a copy of production before deploy:
  - alembic up/down/up for 0042;
  - the debtor count equals the number of loans with a contact;
  - loan contacts are identical after the round trip;
  - FORCE RLS and grants are as above;
  - no reminder is queued by the rehearsal itself.
- **Approval:** nothing is merged, deployed or pushed without the owner's yes.
