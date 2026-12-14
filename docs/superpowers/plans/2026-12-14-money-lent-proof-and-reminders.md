# Money Lent: Proof, Borrower Contacts and Reminders Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Money-lent records carry proof documents, the borrower's mobile and email, and repayment reminders that the owner sends from their own WhatsApp or mail app, or that WorthWise emails on a schedule (automatic WhatsApp is built but switched off).

**Architecture:** One migration adds contact and reminder columns to `lending` plus two tables (`lending_document`, `lending_reminder`). The API in `app/api/v1/lendings.py` grows contacts, documents and a "prepared" reminder endpoint. A new message module renders all reminder text. A public borrower router, reached by an HMAC link, lets the borrower stop reminders. The 15-minute timer sends the automatic stages. The React `MoneyLent` component shows everything, and a small public `/borrower` page serves the borrower.

**Tech Stack:** FastAPI, async SQLAlchemy, Alembic, Postgres RLS, httpx, pytest; React 18, TanStack Query, Tailwind 3, vitest.

**Spec:** `docs/superpowers/specs/2026-12-14-money-lent-proof-and-reminders-design.md`

## Global Constraints

- Phone numbers are stored as E.164: `+` then 8 to 15 digits. Spaces, dashes and brackets are stripped before checking. Nothing is country-specific.
- `reminder_mode` is one of `off`, `manual` or `auto`. New loans default to `manual`, and so do existing rows.
- If `auto` is chosen without a due date or without an email, return a 422 with the exact detail: `automatic reminders need a due date and the borrower's email`.
- The amount owed is the existing `outstanding`. Interest is never added. A loan is settled when outstanding is at or below zero.
- **Stages:** `before` is the due date minus 3 days. `due` is the due date. `overdue` n is the due date plus 7·n days, for n = 1 to 6.
- Automatic sends happen at or after 09:00 in the lender's time zone, or in UTC when no zone is set.
- **The lender** is the loan's `created_by` user. If that user is gone, it is the organization's first owner. Their display name falls back to their email.
- **Automatic emails:** `From: <lender name> via WorthWise <smtp_from or smtp_username>`, `Reply-To: <lender email>`. The body ends with `Sent by WorthWise for <lender name>`.
- **Documents:** up to 20 per loan, PDF, JPEG or PNG, size limited by `attachment_max_bytes`, stored through `app/services/attachments.py`.
- **History:** newest first, last 50.
- **Borrower link:** the token is `<lending id>.<hmac>`. The HMAC is HMAC-SHA256 over `"<lending id>:<borrower_link_version>"`, keyed with a key derived from `WW_MASTER_KEY`, and url-safe base64 without padding. Compare in constant time. Every bad token gets the same 404.
- **WhatsApp settings:** `WW_WHATSAPP_ENABLED` (default false), `WW_WHATSAPP_TOKEN`, `WW_WHATSAPP_PHONE_NUMBER_ID`, `WW_WHATSAPP_TEMPLATE`.
- **Access:** reading follows the existing `_visible(ctx, ln)` and `VIEW` rules. Every change needs `transaction.create`, plus `ctx.require_project_write(ln.project_id)`.
- **Screens** must fit 390 px and pass the existing contrast audit (`CONTRAST_JS`). Use `text-xs` at the smallest; never `text-[10px]` or `text-[11px]`.
- **Integration tests:** run from `backend/` with `WW_TEST_DATABASE_URL=postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/ww_test2 ./.venv/Scripts/python.exe -m pytest <path> -p no:logging -q`. Use 127.0.0.1, never localhost. Never run two pytest processes against one database.
- **Frontend checks:** run from `frontend/`: `npx tsc --noEmit -p .` and `npx vitest run`.
- **Commits** go on branch `feat/money-lent-reminders`. Write the message to a file in the scratchpad and use `git commit -F`. End it with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Do not push, merge or deploy.

## Review Focus

1. **A phone typed in a local or loose format** (`98765 43210`, `(+44) 20-7946-0958`, `0044…`): a missing `+` is a 422 that says so; separators are accepted and stripped. Test in Task 2.
2. **A borrower name or message with `&`, `#`, `?`, a newline or non-ASCII text** (`Zoë & Co`): the wa.me and mailto links still carry the whole message. Test in Task 10.
3. **The due date changes after stages were sent, or is moved into the past:** the new due date starts fresh stages, the old history stays, and nothing is sent in a burst. Test in Task 6.
4. **The lender's account is gone** (`created_by` is null): the lender falls back to the first owner, and the timer, renderer and borrower page don't crash. Test in Task 4.
5. **Old or malformed borrower links** (from before the email changed, no dot, a wrong id, garbage): each gets the same 404, never a 500. Test in Task 5.

---

### Task 1: Migration, models and settings

**Files:**
- Create: `backend/migrations/versions/0025_lending_contacts_reminders.py`
- Modify: `backend/app/models/lending.py`, `backend/app/models/__init__.py` (register the new models), `backend/app/db/rls.py` (add the new tables to the household-scoped list after `"lending_entry"`), `backend/app/core/config.py`
- Test: `backend/tests/integration/test_lending_contacts.py` (new)

**Interfaces:**
- Produces:
  - `Lending.contact_phone: str | None`, `contact_email: str | None`, `reminder_mode: str` (server default `'manual'`), `borrower_link_version: int` (server default 0), `stopped_at: datetime | None`, `whatsapp_consent_at: datetime | None`.
  - `LendingDocument`, the same columns as `HoldingDocument` but with `lending_id` (FK `lending`, cascade).
  - `LendingReminder`: `household_id`, `lending_id` (FK cascade), `channel` String(10), `how` String(10), `stage` String(10), `overdue_number` SmallInteger nullable, `status` String(10), `error` String(300) nullable, `for_due_on` Date. It has the `TimestampMixin` `created_at`.
  - Settings `whatsapp_enabled: bool = False`, `whatsapp_token: str = ""`, `whatsapp_phone_number_id: str = ""`, `whatsapp_template: str = ""`.

- [ ] **Step 1: Write the failing test** `test_new_columns_default_for_existing_loans`. Create a loan through the API, then read the row with the test session. Assert `reminder_mode == "manual"`, `borrower_link_version == 0`, and that `stopped_at` and `contact_phone` are None. Assert that `"lending_reminder"` and `"lending_document"` are in `app.db.rls` `HOUSEHOLD_SCOPED_TABLES`, or whatever the list at `rls.py:52` is named.
- [ ] **Step 2: Run it.** Expected: FAIL (no attribute `reminder_mode`).
- [ ] **Step 3: Write the migration in the style of `0021_portfolio_depth.py` and `0024_nominee_notified.py`.**
  - Set `down_revision = "0024_nominee_notified"`.
  - Add the columns only if absent (inspect first, as 0024 does).
  - Create both tables, with an index on `lending_id`.
  - Create a partial unique index `uq_lending_reminder_auto_stage` on `(lending_id, channel, stage, coalesce(overdue_number, 0), for_due_on) WHERE how = 'auto'`. Use `coalesce` so that a NULL `overdue_number` still collides.
  - Apply `household_scoped_policy_sql(t)` when the table has no policy yet.
  - In a `DO $$ … IF EXISTS role` block, `GRANT SELECT, INSERT, UPDATE, DELETE … TO ww_app` and `GRANT SELECT ON lending, lending_entry, lending_reminder, app_user TO ww_system`.
  - The downgrade reverses all of it.
- [ ] **Step 4: Add the model fields and settings, and register the models.**
- [ ] **Step 5: Run the test, then the whole `tests/integration/test_lendings.py`.** Expected: PASS. Then run alembic upgrade and downgrade once against a scratch database: `WW_DATABASE_URL_SYNC=… ./.venv/Scripts/python.exe -m alembic upgrade head`, then `downgrade -1`, then `upgrade head`. Expected: no errors.
- [ ] **Step 6: Commit** `feat(lending): columns and tables for contacts, proof and reminders`.

### Task 2: Contacts and reminder method in the API

**Files:**
- Modify: `backend/app/schemas/lending.py`, `backend/app/api/v1/lendings.py`
- Test: `backend/tests/integration/test_lending_contacts.py`

**Interfaces:**
- Consumes the Task 1 columns.
- Produces:
  - `LendingIn` and `LendingUpdate` gain `contact_phone: str | None`, `contact_email: str | None` and `reminder_mode: Literal["off","manual","auto"]`. On `LendingIn` it defaults to `"manual"`; on `LendingUpdate` it is optional.
  - `normalize_phone(v: str | None) -> str | None` lives in `app/schemas/lending.py`. It strips spaces, `-`, `(` and `)`. An empty string becomes None. Anything else that isn't `^\+\d{8,15}$` raises `ValueError("enter the mobile number with its country code, starting with +")`.
  - Validate the email the way the nominees schema does (`nominees.py:36`); lowercase it, and treat empty as None.
  - `LendingRead` gains `contact_phone`, `contact_email`, `reminder_mode`, `stopped: bool`, `stopped_on: date | None`, `whatsapp_agreed: bool` and `whatsapp_available: bool` (the `settings.whatsapp_enabled` value).
  - For PATCH, use `model_fields_set` so that a field left out stays unchanged while an explicit null clears it.

- [ ] **Step 1: Write failing tests:**
  - `test_contacts_are_normalised_and_returned`: send `"+44 (20) 7946-0958"` and receive `"+442079460958"`. Send `"Ravi@Example.com "` and receive `"ravi@example.com"`. `reminder_mode` is `"manual"` by default.
  - `test_phone_without_country_code_is_refused`: `"98765 43210"` gets a 422 whose detail mentions `country code`. `"+12345"` (too short) gets a 422.
  - `test_auto_needs_due_date_and_email`: POST with `reminder_mode="auto"` and no email gets a 422 with the exact constraint text. So does a PATCH to `auto` on a loan without `due_on`. PATCH to `auto` with both set gets a 200.
  - `test_changing_email_bumps_link_and_clears_stop`: set `stopped_at` and `borrower_link_version=0` directly in the DB. PATCH the same email (in a different case) and nothing changes. PATCH a new email and the version becomes 1 and `stopped` becomes false. PATCH `reminder_mode` only and `stopped` stays as it was. Removing the email (null) also clears the stop and bumps the version.
  - `test_reading_contacts_needs_only_view`: a nominee of the project (use the fixtures `test_nominees.py` uses) sees `contact_phone`. Their PATCH is refused with 403.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the schema fields and validators. Add `_check_mode(ln)` (raises the 422 after the fields are applied, on both create and update) and `_set_email(ln, new)` (bumps the version and clears `stopped_at` only when the address really changes). Extend `_read`.
- [ ] **Step 4: Run** `test_lending_contacts.py` and `test_lendings.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(lending): borrower contacts and reminder method`.

### Task 3: Proof documents

**Files:**
- Modify: `backend/app/api/v1/lendings.py`, `backend/app/schemas/lending.py`
- Test: `backend/tests/integration/test_lending_documents.py` (new)

**Interfaces:**
- Consumes `LendingDocument` (Task 1), plus `att.store_upload`, `att.resolve`, `att.sanitize_filename` and `att.content_disposition`.
- Produces:
  - `LendingDetail.documents: list[LendingDocumentRead]`, where each item is `{id, name, content_type, size, created_at}` (the shape holdings use).
  - Routes `POST /lendings/{id}/documents` (201, returns `LendingDetail`), `GET /lendings/{id}/documents/{doc_id}` (`FileResponse` with the holdings headers) and `DELETE /lendings/{id}/documents/{doc_id}` (returns `LendingDetail`).
  - `MAX_DOCUMENTS = 20`; at the limit the 422 reads `a loan keeps up to 20 documents; remove one first`.

- [ ] **Step 1: Write failing tests.** Copy the upload and fixture approach from the existing holding-document tests (`grep -rn "documents" backend/tests/integration`).
  - `test_add_open_remove_document`: upload a PDF, open it and get the same bytes with `X-Content-Type-Options: nosniff`, remove it, and the file is gone from disk.
  - `test_document_limits`: a 21st document gets a 422, and so does a `.txt` file.
  - `test_documents_follow_project_access`: a member without access to the loan's project gets 404 on GET. A nominee of the project can GET but gets 403 on POST.
- [ ] **Step 2: Run them.** Expected: FAIL (404 route).
- [ ] **Step 3: Implement**, mirroring `holdings.py:283-315` (`_documents`, `_document`, the three routes).
- [ ] **Step 4: Run** the new file. Expected: PASS.
- [ ] **Step 5: Commit** `feat(lending): keep proof documents with money lent`.

### Task 4: One message renderer and the "prepared" endpoint

**Files:**
- Create: `backend/app/services/lending_reminders.py`
- Modify: `backend/app/api/v1/lendings.py`, `backend/app/schemas/lending.py`
- Test: `backend/tests/test_lending_messages.py` (new, pure), `backend/tests/integration/test_lending_contacts.py`

**Interfaces:**
- Produces:
  - `@dataclass Lender: name: str, email: str | None, time_zone: str | None`
  - `async def lender_for(session, ln: Lending) -> Lender`: uses `created_by`; if that is null or missing, the first active owner by `HouseholdMember.created_at`. The name falls back to the email.
  - `@dataclass Message: subject: str, text: str`
  - `def render(person: str, owed: Decimal, currency: str, due_on: date | None, today: date, lender: str, interest_rate: Decimal | None, *, footer: str | None = None) -> Message`
  - `ReminderRead {id, channel, how, stage, overdue_number, status, created_at}`. `LendingDetail.reminders: list[ReminderRead]`, newest first, at most 50.
  - `POST /lendings/{id}/reminders/prepared` takes the body `{channel: Literal["email","whatsapp"]}` and returns `{subject, text}`.
- **Message copy**, which tests assert on (amounts use `formatMoney`-style `1,000.00 USD`; dates like `20 Dec 2026`):
  - The subject is `A reminder about the money from <lender>`.
  - The text, line by line:
    - `Hello <person>,`
    - A blank line.
    - When due today or later: `This is a friendly reminder that <owed> is due on <date>.` When past due: `This is a friendly reminder that <owed> was due on <date> and is still outstanding.` With no due date: `This is a friendly reminder that <owed> is still outstanding.`
    - Only when an interest rate is recorded: `As agreed, interest is <rate>% a year.`
    - A blank line.
    - `Thank you,`
    - `<lender>`
    - Then `footer`, when one is given.

- [ ] **Step 1: Write failing tests.**
  - Pure: `test_render_due_soon`, `test_render_overdue`, `test_render_without_due_date`, `test_render_mentions_rate_only_when_recorded`. Assert the exact lines and that interest never changes the amount.
  - Integration:
    - `test_prepared_records_one_row_per_channel_per_day`: two email taps on the same day leave one `manual`/`prepared` row, and a WhatsApp tap adds a second. The response text contains `Hello Ravi`.
    - `test_prepared_refused_when_settled_or_no_contact`: on a closed loan, a 422 `this loan is settled`. A `whatsapp` request with no phone gets a 422 `add the borrower's mobile first`.
    - `test_lender_falls_back_to_first_owner` (Review Focus 4): set `created_by = NULL` in the DB, prepare, and the text names the first owner.
  - For a prepared row, store `stage` as `due` when today ≤ due date or there is no due date, else `overdue`; leave `overdue_number` null. Set `for_due_on` to the due date, or to the loan's `lent_on` when there is none.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the module and the endpoint. "One per channel per day" means a `manual` row for this loan and channel whose `created_at` date equals `_today()` already exists, so the endpoint inserts nothing and still returns the text. Add `reminders` to `_detail`.
- [ ] **Step 4: Run** both test files. Expected: PASS.
- [ ] **Step 5: Commit** `feat(lending): reminder wording and owner-sent reminders`.

### Task 5: Borrower link and the public borrower endpoints

**Files:**
- Modify: `backend/app/core/crypto.py` (add `derive_key(label: bytes) -> bytes`: HMAC-SHA256 of the label, keyed with `_load_master_key()`)
- Create: `backend/app/api/v1/borrower.py`; register it in `backend/app/api/v1/router.py` with no auth dependency, the way `nominations/accept` gets its session
- Modify: `backend/app/services/lending_reminders.py`
- Test: `backend/tests/integration/test_borrower_link.py` (new)

**Interfaces:**
- Produces, in `lending_reminders.py`:
  - `def borrower_token(lending_id: uuid.UUID, version: int) -> str`
  - `def borrower_link(lending_id, version) -> str` returns `f"{settings.frontend_base_url}/borrower?token={token}"`
  - `async def find_by_token(token: str) -> Lending | None` reads with `core_db.system_session()`, then checks with `hmac.compare_digest`; anything malformed returns None.
- Routes:
  - `GET /borrower/{token}` returns `{lender, person, currency, owed, due_on, reminders_on, stopped, whatsapp_available, whatsapp_agreed}`. Here `reminders_on` is `mode == "auto" and not stopped`, and `whatsapp_available` is `settings.whatsapp_enabled and phone is not None`.
  - `POST /borrower/{token}/stop` sets `stopped_at` if it is unset and returns the same body.
  - `POST /borrower/{token}/whatsapp` returns 404 while `whatsapp_enabled` is false or there is no phone; otherwise it sets `whatsapp_consent_at`.
  - Writes go through `nominees.scoped_session(ln.household_id, lender user id)`.
  - Every failure is `404 {"detail": "this link is not valid any more"}`.

- [ ] **Step 1: Write failing tests.**
  - `test_borrower_sees_only_the_facts`: the keys equal the set above exactly.
  - `test_stop_is_a_post_and_sticks`: GET twice and `stopped` is still false. POST stop and it is true. The owner's detail now shows `stopped: true`.
  - `test_old_and_bad_tokens_are_404` (Review Focus 5): change the email, then the old token gets 404. Also `"garbage"`, `"<uuid>"` with no dot, `"<other uuid>.<valid hmac of first>"` and `"not-a-uuid.abc"` each get 404 with the same body.
  - `test_whatsapp_consent_404_while_switched_off`, and with the setting monkeypatched on, a 200 with `whatsapp_agreed: true`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(lending): borrower link to stop reminders`.

### Task 6: Mail headers and the automatic email schedule

**Files:**
- Modify: `backend/app/services/mailer.py`. `send(to, subject, body, *, reply_to: str | None = None, from_name: str | None = None)` and `_deliver` take the same arguments. Use `email.utils.formataddr((from_name, sender))` for `From`, and set `Reply-To` when one is given.
- Modify: `backend/app/services/lending_reminders.py`, `backend/app/services/recurring_worker.py`, `backend/app/api/v1/lendings.py` (`next_reminder_on`)
- Test: `backend/tests/test_lending_messages.py` (pure stage tests), `backend/tests/integration/test_lending_schedule.py` (new)

**Interfaces:**
- Produces:
  - `def current_stage(due_on: date, today: date) -> tuple[str, int | None] | None` returns:
    - `("before", None)` when `today == due_on - 3d`;
    - `("due", None)` when `today == due_on`;
    - `("overdue", n)` when `n = (today - due_on).days // 7` is between 1 and 6. The stage stays current for 7 days, so a missed day still sends the most recent overdue stage once.
    - None otherwise.
  - `def next_stage_on(due_on: date, today: date, sent: set[tuple[str, int | None]]) -> date | None`: the earliest stage date at or after today whose stage is not in `sent`.
  - `async def run_lending_reminders(now: datetime | None = None) -> int` returns how many messages were sent.
  - `LendingRead.next_reminder_on: date | None`, set only when the mode is `auto`, the loan isn't stopped or settled, and it has a due date.
- **Runner rules:**
  1. Read candidates with `system_session`: `reminder_mode='auto'`, `due_on` not null, `stopped_at` null, owed above 0, and an email present. Compute owed from `lending_entry` the same way `_totals` does; reuse it rather than copying.
  2. Per loan, resolve the lender. `today` is the lender's local date (use `reminders._local_now`). Skip the loan before 09:00 local.
  3. Find the `current_stage`. Skip if an `auto` row already exists for `(lending, "email", stage, n, due_on)` with status `sent`. Also skip if it is `failed` and its `created_at` local date is earlier than today, which is the "retry the same day only" rule.
  4. Render with `footer = "\n--\nStop these reminders: <link>\nSent by WorthWise for <lender>"`. Send with `mailer.send(email, subject, text, reply_to=lender.email, from_name=f"{lender.name} via WorthWise")`.
  5. Write the row (or update the failed one) through `scoped_session`. Since `mailer.send` doesn't raise, insert the row before sending. Treat an `IntegrityError` on insert as "already sent by a parallel run" and skip the send.
  6. Wire it into `run_forever` next to `run_reminders`, logging `"borrower reminders sent: %s"`.

- [ ] **Step 1: Write failing tests.**
  - Pure: `test_current_stage_table`, parametrized for due on 20 Dec: 17 Dec gives before, 18 Dec None, 20 Dec due, 21 Dec None, 27 Dec overdue 1, 30 Dec overdue 1, 3 Jan overdue 2, 31 Jan overdue 6, 7 Feb None. Also `test_next_stage_on_skips_sent`.
  - Integration (the `mails` fixture must accept `**kw` and record it). Use `now` values in UTC for a lender whose `time_zone` is `Asia/Kolkata`:
    - `test_each_stage_once_with_headers`: a run at 09:30 local on the `before` day sends one mail whose `reply_to` is the owner email and whose `from_name` ends with `via WorthWise`. A second run that day sends nothing.
    - `test_not_before_nine_local`: 08:59 local sends nothing; 09:00 sends.
    - `test_no_burst_after_downtime`: the first run is on due+16 and sends only overdue 2. The history has one row.
    - `test_cap_of_six`: a run on due+49 sends nothing.
    - `test_stops_when_settled_or_borrower_stops`.
    - `test_new_due_date_starts_fresh_stages` (Review Focus 3): send `due`, PATCH `due_on` 10 days later, run on the new due date, and a second `due` row exists with the new `for_due_on`. PATCH `due_on` to 30 days in the past, run, and only overdue 4 is sent.
    - `test_failed_send_retries_same_day_only`: monkeypatch `mailer.send` to raise inside the runner's try, or simulate it by inserting a `failed` row. The same day retries; the next day doesn't.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the mailer arguments, the stage functions, the runner, the timer wiring and `next_reminder_on`. A send failure here means an exception from building or queueing the message; record `failed` with `str(exc)[:300]`.
- [ ] **Step 4: Run** the new files plus `test_reminders.py` and `test_nominees.py`, since the mailer signature changed. Expected: PASS.
- [ ] **Step 5: Commit** `feat(lending): automatic email reminders to borrowers`.

### Task 7: Automatic WhatsApp sender, behind its switch

**Files:**
- Create: `backend/app/services/whatsapp.py`
- Modify: `backend/app/services/lending_reminders.py`
- Test: `backend/tests/integration/test_lending_schedule.py`

**Interfaces:**
- Produces `async def send_template(to_e164: str, params: list[str]) -> None`. It POSTs to `https://graph.facebook.com/v20.0/{settings.whatsapp_phone_number_id}/messages` with a bearer `whatsapp_token` and the body `{"messaging_product":"whatsapp","to":digits,"type":"template","template":{"name":settings.whatsapp_template,"language":{"code":"en"},"components":[{"type":"body","parameters":[{"type":"text","text":p} for p in params]}]}}`. The params are borrower, amount owed, due date and lender. It raises on a non-2xx response.
- The runner adds a `whatsapp` channel row per stage only when `settings.whatsapp_enabled`, a phone and `whatsapp_consent_at` are all present. Failures record `failed`. A loan with an agreed WhatsApp but no email is also a candidate.

- [ ] **Step 1: Write failing tests.**
  - `test_no_whatsapp_while_switched_off`: with consent and a phone but the switch off, no call is made (monkeypatch `send_template` to record).
  - `test_whatsapp_when_on_and_agreed`: with the switch on, one call per stage, with the params in order.
  - `test_whatsapp_needs_consent`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Never log the token.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(lending): automatic WhatsApp sender, off by default`.

### Task 8: Money lent in the owner's digest

**Files:**
- Modify: `backend/app/services/reminders.py` (`_due_items`)
- Test: `backend/tests/integration/test_reminders.py`

**Interfaces:**
- Consumes the owed computation from Task 6.
- Produces extra `Due` items:
  - A loan with owed above 0 and `start <= due_on <= end` gets the title `Money lent to <person>`, the amount owed and the loan currency.
  - A loan with owed above 0, `due_on < start` and `(start - due_on).days % 7 == 0` gets the title `Money lent to <person>, overdue since <d Mon>`.
  - Both use the loan's `project_id`, so the existing project filter applies.

- [ ] **Step 1: Write failing tests.**
  - `test_digest_lists_money_lent_due_soon`.
  - `test_digest_lists_overdue_weekly`: present on due+7, absent on due+8.
  - `test_settled_loan_not_listed`.
  - `test_member_without_project_access_does_not_see_it`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `test_reminders.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(reminders): money lent in the morning digest`.

### Task 9: Backup and restore

**Files:**
- Modify: `backend/app/services/backup.py` (add `"lending_reminder"` to `TABLES` after `"lending_entry"`; extend the comment so `lending_document` is excluded like `holding_document`)
- Test: `backend/tests/integration/test_backup_restore.py`

- [ ] **Step 1: Write the failing test** `test_lending_contacts_and_history_round_trip`. Set the phone, email, `auto`, a stopped borrower, consent, `borrower_link_version=2`, one prepared reminder and one document. Back up and restore into a fresh org. Every column comes back, the reminder row comes back, and documents are empty.
- [ ] **Step 2: Run it.** Expected: FAIL (`lending_reminder` missing).
- [ ] **Step 3: Implement.** Columns travel with the table; check that the format version doesn't need bumping (an old backup without the new columns must still restore, getting the defaults). Add an assertion for that using the stored v2 fixture if one exists.
- [ ] **Step 4: Run** `test_backup_restore.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(backup): carry borrower contacts and reminder history`.

### Task 10: The money-lent screen

**Files:**
- Create: `frontend/src/lib/lending.ts`, `frontend/src/lib/lending.test.ts`, `frontend/src/components/DocumentList.tsx`
- Modify:
  - `frontend/src/lib/api.ts`
  - `frontend/src/components/MoneyLent.tsx`
  - `frontend/src/components/Investments.tsx`: its `Documents` uses `DocumentList`. Extract one shared component with props `{docs, canRecord, hint, onOpen(docId), onAdd(file), onRemove(docId)}`.

**Interfaces:**
- Consumes the Task 2–6 API fields.
- Produces:
  - `api.ts`: add to `Lending` `contact_phone`, `contact_email`, `reminder_mode: ReminderMode`, `stopped`, `stopped_on`, `whatsapp_agreed`, `whatsapp_available` and `next_reminder_on`. Add to `LendingDetail` `documents` and `reminders`.
  - `wwApi` gains `addLendingDocument`, `lendingDocumentUrl` (blob URL, as for holdings), `deleteLendingDocument` and `prepareReminder(id, channel) => {subject, text}`. `createLending` and `updateLending` bodies accept the three new fields.
  - `lib/lending.ts`:
    - `type ReminderMode = 'off'|'manual'|'auto'`
    - `waLink(phone: string, text: string): string` returns `https://wa.me/<digits only>?text=<encodeURIComponent(text)>`
    - `mailtoLink(email: string, subject: string, body: string): string` uses `encodeURIComponent` for both, so spaces are `%20`, not `+`
    - `METHOD_HELP: Record<ReminderMode, string>`
    - `statusLines(d: Lending): string[]` produces:
      - `Borrower asked to stop reminders on <d Mon>`
      - `Automatic reminders need a due date and an email`, when the mode is auto but it can't send
      - `Next automatic reminder: <d Mon>`
      - `Automatic WhatsApp is not available yet; automatic reminders go by email`, when the mode is auto and `!whatsapp_available`
- **Screen:**
  - The new-loan form gets Mobile (placeholder `+91 98765 43210`), Email and the method as three radio choices, each with its `METHOD_HELP` line. Its default is "I send them".
  - The loan panel shows contacts, the method (editable when `canRecord`), the status lines, `DocumentList` (hint `Proof: promissory note, transfer receipt, messages (PDF, JPEG or PNG)`) and the remind buttons. "Remind on WhatsApp" shows only with a phone and "Remind by email" only with an email. The buttons are hidden when the loan is closed, when the method is `off`, and when `!canRecord`.
  - After the buttons comes a history list: date, channel, `sent automatically` / `prepared by you` / `failed`.
  - **Button behaviour.** Avoid popup blocking: for WhatsApp, open `const w = window.open('', '_blank')` synchronously in the click handler, then `await prepareReminder`, then set `w.location.href = waLink(...)`; if the request fails, close `w` and call `onError`. For email, `await prepareReminder` and then `window.location.href = mailtoLink(...)`.

- [ ] **Step 1: Write failing unit tests** in `lending.test.ts`:
  - `waLink('+44 20 7946 0958', 'Hello Zoë & Co\n#1?')` equals `https://wa.me/442079460958?text=Hello%20Zo%C3%AB%20%26%20Co%0A%231%3F` (Review Focus 2).
  - `mailtoLink` encodes `&`, `?` and newlines.
  - `statusLines`: one case for each of the four lines and for an empty result.
- [ ] **Step 2: Run** `npx vitest run src/lib/lending.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement** `lib/lending.ts`, the API types and methods, `DocumentList` (with Investments switched to it) and the `MoneyLent` changes.
- [ ] **Step 4: Run** `npx tsc --noEmit -p .` and `npx vitest run`. Expected: all pass (197 earlier tests plus the new ones).
- [ ] **Step 5: Commit** `feat(ui): contacts, proof and reminders on money lent`.

### Task 11: The public borrower page

**Files:**
- Create: `frontend/src/components/BorrowerPage.tsx`, `frontend/src/lib/borrower.ts` (with `borrower.test.ts`)
- Modify: `frontend/src/App.tsx`. When `window.location.pathname === '/borrower'`, render `<BorrowerPage />` before any sign-in or boot logic, next to the `/nominee` handling at line 72. It must never trigger the auth redirect or the token refresh.

**Interfaces:**
- `lib/borrower.ts`:
  - `tokenFrom(search: string): string | null`
  - `fetchBorrower(token)`, `stopReminders(token)` and `agreeWhatsapp(token)`. These use `fetch('/api/v1/borrower/…')` directly, not the `api` axios instance, which carries auth interceptors. A non-2xx response throws `Error('This link is not valid any more.')`.
- **Page:**
  - The heading is `Money from <lender>` and shows the amount owed with the due date. When reminders are on, it shows the button "Stop these reminders". After stopping it shows `Reminders stopped. <lender> has been told.` (the owner sees it on the loan).
  - When `whatsapp_available && !whatsapp_agreed && reminders_on`, a second button "Get them on WhatsApp instead" appears.
  - A bad token shows the error text and nothing else.
  - The page links to no app navigation. It fits 390 px.

- [ ] **Step 1: Write failing unit tests:** `tokenFrom('?token=abc.def')` is `'abc.def'`; `tokenFrom('')` is null; `fetchBorrower` throws the friendly message on 404 (stub `fetch`).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npx tsc --noEmit -p .` and `npx vitest run`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(ui): borrower page to stop reminders`.

### Task 12: Browser check on the local copy

**Files:**
- Scratchpad only: the `ui2/` setup, with `seed.py`, `lib.mjs`, `CONTRAST_JS` and `MOBILE_JS`, a backend on 8012 and Vite on 5176. Migrate `ww_ui` to 0025 first.

- [ ] **Step 1:** Seed a loan with a phone, email, `auto`, a due date and one PDF.
- [ ] **Step 2: As the owner at 1280 px and 390 px**, screenshot the Money lent tab and the open loan. Run the contrast and phone audits. Expected: no failures, and no horizontal overflow at 390 px.
- [ ] **Step 3:** Tap "Remind by email" and "Remind on WhatsApp" with the opened URL intercepted. Expected: a `mailto:` and a `wa.me` URL carrying the message, and two `prepared` history rows.
- [ ] **Step 4: As a nominee of the project,** the details, documents and history show, with no buttons or edit controls.
- [ ] **Step 5:** Open `/borrower?token=<from borrower_link>` signed out. It shows the facts. Stop works and the owner's loan shows the stop line. A bad token shows the error. Repeat the audits at 390 px.
- [ ] **Step 6:** Run the full backend suite (one pytest process) and the frontend suite. Expected: all pass. Commit any fixes as `fix(ui): …`.
