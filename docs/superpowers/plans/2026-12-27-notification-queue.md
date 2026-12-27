# Notification queue and to-do alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One notification queue that every automated message goes through, then to-do alerts the day before the target date (email and WhatsApp) on it, then money-lent reminders moved onto it.

**Architecture:** A `notification` table (household-scoped, forced RLS) holds one row per message to send, keyed by a unique `dedupe_key`; it never holds message text. Per-kind *producers* queue rows on the existing 15-minute timer; one *sender* claims due rows with `FOR UPDATE SKIP LOCKED`, asks the kind's `prepare()` whether the message is still wanted and what it says, marks the row `sending` and commits **before** delivering, then records `sent` or the error. Part A (Tasks 1–7) ships the queue, to-do alerts, Profile settings and the privacy notice and can go live on its own; Part B (Tasks 8–9) moves money-lent reminders onto the queue.

**Tech Stack:** FastAPI, async SQLAlchemy, Postgres (FORCE RLS, roles `ww_app` / `ww_system`), Alembic, pytest (+pytest-xdist); React + TypeScript + React Query, vitest (happy-dom).

**Spec:** `docs/superpowers/specs/2026-12-27-notification-queue-design.md`

## Global Constraints

- Every automated email ends with the line `Automated message from countpanda.com` (money-lent keeps its own `auto_footer` wording unchanged: `Automated message from countpanda.com, sent for {lender_name}`).
- To-do alert send moment: **09:00 in the recipient's time zone** (`app_user.time_zone`; missing or unknown → UTC) on the **day before** `due_on`. A month to-do is stored as its 1st, so "the day before" is the last day of the month before; one rule covers both.
- Nothing is queued once the recipient's local date has reached `due_on`; a queued row whose date has arrived is `cancelled`.
- `dedupe_key` formats, exactly: to-dos `todo_due:{todo_id}:{due_on ISO}:{m|d}:{user_id}:{channel}`; loans `lending:{lending_id}:{due_on ISO}:{stage}:{n or 0}:{channel}`.
- Status values exactly: `queued`, `sending`, `sent`, `failed`, `cancelled`. Channels exactly: `email`, `whatsapp`.
- At most 3 delivery attempts; only transient errors are retried; a row left in `sending` is never retried.
- `last_error` ≤ 300 characters and built by `error_label()` only — never `str(exc)`, never message text, title, notes or address.
- No message text, to-do title or notes in `notification` rows or in log lines. To-do **notes** never go into any message.
- Finished rows (`sent`, `failed`, `cancelled`) are deleted after `RETENTION_DAYS = 397` (at least 13 months).
- WhatsApp is used only when switched on and configured, **and** the person has a number, has opted in, and has that alert on. While WhatsApp is off, nothing is queued for it.
- `ww_system` gets **SELECT only** on `notification`; every write happens on `ww_app` inside one organisation's RLS context.
- Legal text in `frontend/src/legal/pages.tsx` changes in the same release (Task 7 is in Part A).
- Never put a real user's personal data in code or tests; never read `.env` or anything in Downloads.

## Review Focus

1. **A recipient whose account was erased** (`email` NULL, `whatsapp_number` NULL after the deletion webhook) with a row already queued → the row is `cancelled`, nothing is sent, no crash. Test in Task 5.
2. **A to-do title with a newline or a link** → the email Subject is one line (a raw newline in a header makes the mail library throw, which would fail the alert), and the WhatsApp parameter is one line. Test in Task 3.
3. **An organisation closed** (`household.is_active = false`) after rows were queued → those rows are `cancelled` by the sender, not left `queued` forever. Test in Task 2.
4. **A stored time zone that is not a real zone** (for example `"Mars/Base"`) → treated as UTC, the run does not raise. Test in Task 3.
5. **Two timer runs at the same moment** (two workers, or a slow run overlapping the next) → each row is delivered once. Test in Task 2.

---

## File map

| File | Responsibility |
|---|---|
| `backend/app/models/notification.py` (new) | `Notification` model |
| `backend/app/models/user.py` | four new person-level fields |
| `backend/app/models/__init__.py` | export `Notification` |
| `backend/app/db/rls.py` | `"notification"` in `HOUSEHOLD_SCOPED_TABLES` |
| `backend/migrations/versions/0039_notification_queue.py` (new) | table, indexes, RLS, grants, user columns |
| `backend/app/services/notifications.py` (new) | queue, kind registry, sender, error rules, purge, `run_notifications` |
| `backend/app/services/whatsapp.py` | `send_template(..., template=None)` |
| `backend/app/core/config.py` | `whatsapp_templates: dict[str, str]` |
| `backend/app/services/todo_alerts.py` (new) | `todo_due` producer, `prepare`, renderers |
| `backend/app/services/recurring_worker.py` | call `run_notifications()` each pass |
| `backend/app/api/v1/me.py`, `backend/app/schemas/user.py` | `GET/PUT /me/notifications` |
| `backend/app/api/webhooks.py` | erase the new fields on account deletion |
| `frontend/src/lib/api.ts` | types and calls |
| `frontend/src/components/NotificationSettings.tsx` (new), `Profile.tsx` | Profile section |
| `frontend/src/legal/pages.tsx`, `legal.test.ts` | privacy notice |
| Part B: `backend/app/services/lending_reminders.py`, `backend/app/api/v1/lendings.py`, `backend/app/services/backup.py`, `backend/migrations/versions/0040_lending_history_to_queue.py` (new), frontend lending history labels | money-lent on the queue |

Backend test command (from `backend/`), written `PYTEST` below:
`WW_TEST_DATABASE_URL="postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise" .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`

Frontend tests run from **PowerShell** in `frontend/` (Git Bash breaks vitest here): `npx vitest run <file>`.

---

# Part A — the queue and to-do alerts

### Task 1: The `notification` table and person settings

**Files:**
- Create: `backend/app/models/notification.py`, `backend/migrations/versions/0039_notification_queue.py`, `backend/tests/integration/test_notification_rls.py`
- Modify: `backend/app/models/user.py`, `backend/app/models/__init__.py`, `backend/app/db/rls.py`, `backend/tests/integration/test_migrations.py`

**Interfaces:**
- Produces: `class Notification(Base, UUIDPrimaryKeyMixin, TimestampMixin)`, `__tablename__ = "notification"`, columns:
  `household_id` (FK household CASCADE, not null), `kind: str` (String 30), `subject_id: uuid` (no FK), `channel: str` (String 10), `user_id: uuid | None` (FK app_user SET NULL), `to_address: str | None` (String 320), `dedupe_key: str` (String 200, **unique**), `for_date: date | None`, `stage: str | None` (String 10), `stage_number: int | None` (SmallInteger), `send_at: datetime` (tz, not null), `status: str` (String 10, default/server_default `queued`), `attempts: int` (SmallInteger, default 0), `last_error: str | None` (String 300), `sent_at: datetime | None`.
  Check constraints `status_known` (the five statuses) and `channel_known` (`email`, `whatsapp`). Indexes: partial `ix_notification_due (send_at) WHERE status = 'queued'`, `ix_notification_household_id`, `ix_notification_subject (kind, subject_id)`, `ix_notification_created_at`.
- Produces on `AppUser`: `whatsapp_number: str | None` (String 20), `whatsapp_opt_in_at: datetime | None`, `todo_alert_email: bool` (default and server_default true), `todo_alert_whatsapp: bool` (default and server_default true).

`for_date`, `stage` and `stage_number` are additions to the spec's column list (Ruling: the sender's still-wanted checks and the money-lent history need the target date and stage without parsing keys; phase 2's dunning levels use `stage_number`).

- [ ] **Step 1: Write the failing tests**

In `tests/integration/test_notification_rls.py` (use the `env` fixture; make two orgs with `make_org`; insert rows through `scoped_session(household, user)` from `app.services.nominees`):

```python
async def test_an_organisation_sees_only_its_own_notifications(env): ...
    # row queued in org A; a scoped session for org B selects Notification -> []
    # the same select in org A -> one row
async def test_a_duplicate_key_is_refused(env): ...
    # second insert with the same dedupe_key raises IntegrityError
async def test_unknown_status_is_refused(env): ...
    # status="done" raises IntegrityError
async def test_new_person_settings_default_on(env): ...
    # a fresh AppUser row: todo_alert_email is True, todo_alert_whatsapp is True, whatsapp_number is None
```

In `tests/integration/test_migrations.py` add `test_notification_queue_upgrade_and_downgrade(db_url)` following the file's pattern: after `upgrade head`, table `notification` exists with `relforcerowsecurity = true`, `ww_system` has `SELECT` and no `INSERT`/`UPDATE`/`DELETE` on it (`has_table_privilege`), `app_user` has the four columns; after `downgrade 0038_statement_layouts` both are gone.

- [ ] **Step 2: Run to verify they fail**

Run: `PYTEST tests/integration/test_notification_rls.py tests/integration/test_migrations.py -k "notification"`
Expected: FAIL (ImportError for `app.models.notification`; migration revision not found).

- [ ] **Step 3: Implement**

Model and user fields as above; add `"notification"` to `HOUSEHOLD_SCOPED_TABLES`. Migration `0039_notification_queue` (down_revision `0038_statement_layouts`), written like `0038`: `create_table` guarded by `has_table`, indexes with `IF NOT EXISTS`, `GUC_FUNCTIONS`, `household_scoped_policy_sql("notification")`, grants `SELECT, INSERT, UPDATE, DELETE` to `ww_app` and `SELECT` to `ww_system` (each inside `IF EXISTS pg_roles`), then the four `app_user` columns guarded by `get_columns`. Downgrade drops the columns and the table.

- [ ] **Step 4: Run to verify they pass**

Run: same command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models backend/app/db/rls.py backend/migrations/versions/0039_notification_queue.py backend/tests/integration/test_notification_rls.py backend/tests/integration/test_migrations.py
git commit -m "feat(notifications): notification table and per-person alert settings"
```

---

### Task 2: The queue and the sender

**Files:**
- Create: `backend/app/services/notifications.py`, `backend/tests/integration/test_notifications.py`, `backend/tests/test_notification_errors.py`
- Modify: `backend/app/services/whatsapp.py`, `backend/app/core/config.py`

**Interfaces:**
- Consumes: `Notification` (Task 1); `scoped_session(household_id, user_id)` from `app.services.nominees`; `core_db.system_session()`; `mailer.deliver(to, subject, body, *, reply_to, from_name)`; `whatsapp.send_template`.
- Produces (all in `app/services/notifications.py`):
  - `EMAIL = "email"`, `WHATSAPP = "whatsapp"`, `MAX_ATTEMPTS = 3`, `RETENTION_DAYS = 397`, `BATCH = 500`
  - `@dataclass class Outgoing: channel: str; to: str; subject: str = ""; body: str = ""; params: list[str] = field(default_factory=list); template: str = ""; reply_to: str | None = None; from_name: str | None = None`
  - `@dataclass class Kind: name: str; produce: Callable[[datetime], Awaitable[int]]; prepare: Callable[[AsyncSession, Notification, datetime], Awaitable[Outgoing | None]]`
  - `KINDS: dict[str, Kind]`; `def register(kind: Kind) -> None`
  - `async def queue(session, *, household_id, kind, subject_id, channel, dedupe_key, send_at, user_id=None, for_date=None, stage=None, stage_number=None) -> bool` — `INSERT … ON CONFLICT (dedupe_key) DO NOTHING`; True when a row was added.
  - `def whatsapp_template_for(kind: str) -> str` — `settings.whatsapp_templates.get(kind, "")`, falling back to `settings.whatsapp_template` for `lending_reminder` only.
  - `def whatsapp_ready(kind: str) -> bool` — `whatsapp_enabled` and token and phone-number id non-blank and `whatsapp_template_for(kind)` non-blank.
  - `def error_label(exc: BaseException) -> str` — exception class name, plus `smtp_code` for `smtplib.SMTPResponseException` or `response.status_code` for `httpx.HTTPStatusError`; cut to 300.
  - `def is_transient(exc: BaseException) -> bool` — True for `OSError` (includes timeouts and refused connections), `httpx.TransportError`, `smtplib.SMTPServerDisconnected`, `SMTPResponseException` with a 4xx code, `HTTPStatusError` with 429 or 5xx. Everything else (including `SMTPRecipientsRefused`, other 5xx SMTP, HTTP 4xx, any bug in rendering) is permanent.
  - `async def send_due(now: datetime) -> int` (number delivered), `async def purge_old(now: datetime) -> int`, `async def run_notifications(now: datetime | None = None) -> int` — imports `app.services.notification_kinds` (create it empty in this task; Task 3 adds the first registration), runs every `KINDS[k].produce(now)` (each in its own try/except, logged), then `send_due`, then `purge_old`; returns `send_due`'s count.
- Produces in `whatsapp.py`: `async def send_template(to_e164: str, params: list[str], template: str | None = None) -> None` — uses `template or settings.whatsapp_template`.
- Produces in `config.py`: `whatsapp_templates: dict[str, str] = {}` (env `WW_WHATSAPP_TEMPLATES`, JSON).

`send_due` algorithm (the at-most-once rule; follow it exactly):
1. On `system_session()`: select `id, household_id, user_id, Household.is_active` for rows `status = 'queued' AND send_at <= now`, joined to `household`, ordered by `send_at, id`, limit `BATCH`.
2. Per row, in its own try/except (one row never stops the rest), open `scoped_session(household_id, user_id or household.owner_user_id)`:
   - `SELECT … WHERE id = :id AND status = 'queued' FOR UPDATE SKIP LOCKED`; nothing → rollback, next row.
   - organisation inactive, or kind not in `KINDS` → `cancelled` (inactive) / `failed` with `last_error="unknown kind"`; commit; next.
   - `out = await kind.prepare(session, row, now)`; an exception here → `failed`, `last_error=error_label(exc)`, commit, next. `None` → `cancelled`, commit, next.
   - else `status='sending'`, `attempts += 1`, `to_address = out.to`; **commit**.
3. Deliver outside any transaction: email → `mailer.deliver(out.to, out.subject, out.body, reply_to=out.reply_to, from_name=out.from_name)`; WhatsApp → `whatsapp.send_template(out.to, out.params, template=out.template)`.
4. New `scoped_session`: success → `sent`, `sent_at=now`, `last_error=None`. Failure → if `is_transient(exc) and attempts < MAX_ATTEMPTS` → back to `queued` with `last_error`; else `failed` with `last_error`. Log only `id`, `kind`, `error_label(exc)`.

`purge_old`: on `system_session()` find household ids having rows with `status IN ('sent','failed','cancelled') AND created_at < now - RETENTION_DAYS`; delete them per household in a `scoped_session`. `queued` and `sending` rows are never purged.

- [ ] **Step 1: Write the failing tests**

`tests/test_notification_errors.py` (no database):

```python
def test_network_and_busy_errors_are_transient():
    assert is_transient(TimeoutError()) and is_transient(ConnectionRefusedError())
    assert is_transient(smtplib.SMTPResponseException(451, b"try later"))
    assert is_transient(_http_error(503)) and is_transient(_http_error(429))
def test_refused_addresses_and_4xx_are_permanent():
    assert not is_transient(smtplib.SMTPRecipientsRefused({"a@b.c": (550, b"no")}))
    assert not is_transient(_http_error(400)) and not is_transient(ValueError("bad"))
def test_error_label_never_holds_the_message():
    label = error_label(ValueError("Hello Asha, pay 500 SECRET"))
    assert label == "ValueError" and "SECRET" not in label
    assert error_label(_http_error(503)) == "HTTPStatusError 503"
    assert error_label(smtplib.SMTPResponseException(451, b"x")) == "SMTPResponseException 451"
def test_whatsapp_uses_the_template_given(monkeypatch): ...
    # patch httpx.AsyncClient.post to capture json; send_template("+911234567890", ["a"], template="todo_due_v1")
    # -> body["template"]["name"] == "todo_due_v1"
```

`tests/integration/test_notifications.py` — register a test kind in a fixture with `monkeypatch.setitem(notifications.KINDS, "test_ping", Kind("test_ping", produce, prepare))`, where `prepare` returns `Outgoing(EMAIL, "a@example.test", "Subject", "Body")` (or `None` / raises, per test), and capture `mailer.deliver` with an async fake that appends `(to, subject, body)` or raises a scripted exception. Queue rows with `queue(...)` in a `scoped_session`.

```python
async def test_queuing_the_same_key_twice_keeps_one_row(env)        # second queue() returns False; 1 row
async def test_a_due_row_is_sent_once_and_marked_sent(env)          # 1 delivery; status sent, attempts 1, sent_at set, to_address "a@example.test"
async def test_a_row_is_not_sent_before_its_time(env)               # send_at = now + 1 min -> 0 deliveries, still queued
async def test_two_runs_at_once_send_once(env)                       # await asyncio.gather(send_due(now), send_due(now)) -> 1 delivery
async def test_not_wanted_any_more_is_cancelled(env)                 # prepare returns None -> cancelled, 0 deliveries
async def test_a_temporary_error_is_tried_three_times(env)           # deliver raises TimeoutError; send_due x4 -> 3 deliveries tried, status failed, attempts 3
async def test_a_permanent_error_fails_at_once(env)                  # SMTPRecipientsRefused -> 1 try, failed, attempts 1
async def test_a_row_left_sending_is_never_sent_again(env)           # set status='sending' directly -> send_due delivers nothing
async def test_last_error_never_holds_the_message(env)               # deliver raises ValueError("Body SECRET") -> last_error == "ValueError"
async def test_a_closed_organisation_is_cancelled(env)               # household.is_active=false (system session) -> cancelled, 0 deliveries
async def test_finished_rows_are_purged_after_13_months_only(env)    # sent 398 days old -> gone; sent 300 days -> kept; queued 500 days -> kept
```

- [ ] **Step 2: Run to verify they fail**

Run: `PYTEST tests/test_notification_errors.py tests/integration/test_notifications.py`
Expected: FAIL (ImportError `app.services.notifications`).

- [ ] **Step 3: Implement** the interfaces above, and the `template` parameter and config field.

- [ ] **Step 4: Run to verify they pass**

Run: same, then `PYTEST tests/integration/test_lending_schedule.py tests/integration/test_borrower_link.py` (WhatsApp callers unchanged). Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/notifications.py backend/app/services/notification_kinds.py backend/app/services/whatsapp.py backend/app/core/config.py backend/tests/test_notification_errors.py backend/tests/integration/test_notifications.py
git commit -m "feat(notifications): one queue and one sender - never twice, temporary errors retried, no message text kept"
```

---

### Task 3: To-do alerts on the queue

**Files:**
- Create: `backend/app/services/todo_alerts.py`, `backend/tests/integration/test_todo_alerts.py`
- Modify: `backend/app/services/notification_kinds.py`, `backend/app/services/recurring_worker.py`

**Interfaces:**
- Consumes: `queue`, `Outgoing`, `Kind`, `register`, `whatsapp_ready`, `whatsapp_template_for`, `send_due`, `run_notifications` (Task 2); `member_context` and `_local_now` from `app.services.reminders`; `sees`, `live_project_ids`, `is_only_me` from `app.services.todo_access`; `clean_name`, `fmt_date` from `app.services.lending_reminders`; `whatsapp.template_param`.
- Produces (in `todo_alerts.py`):
  - `KIND = "todo_due"`, `SEND_HOUR = 9`
  - `def alert_day(due_on: date) -> date` → `due_on - timedelta(days=1)`
  - `def dedupe_key(todo_id, due_on: date, is_month: bool, user_id, channel: str) -> str` (format in Global Constraints)
  - `def is_alert_time(local: datetime, due_on: date) -> bool` → `local.date() == alert_day(due_on) and local.hour >= SEND_HOUR`
  - `def channels_for(user: AppUser) -> list[str]` → `email` when `user.email` and `todo_alert_email`; `whatsapp` when `whatsapp_ready(KIND)` and `whatsapp_number` and `whatsapp_opt_in_at` and `todo_alert_whatsapp`
  - `def render_email(name: str, title: str, due_on: date, is_month: bool, where: str, org: str) -> tuple[str, str]`
  - `async def produce(now: datetime) -> int`, `async def prepare(session, row: Notification, now: datetime) -> Outgoing | None`
- `notification_kinds.py` registers `Kind(KIND, produce, prepare)`.

Recipients: the to-do's creator and its assignee (a set: one person once), each only while an **active** member of the to-do's organisation and `sees(member_context(...), folder, live)` is true. `produce` reads on `system_session()`: open to-dos (`done_at IS NULL`, `due_on` between UTC today − 1 and UTC today + 2) of active organisations with their folder; per recipient compute `local = _local_now(now, user.time_zone)`; when `is_alert_time(local, todo.due_on)`, queue one row per channel in `channels_for(user)` with `send_at=now`, `user_id`, `for_date=due_on`, `stage="month" if due_is_month else "day"`, writing in a `scoped_session(household, recipient)`.

`prepare` (on the row's scoped session) returns `None` unless all hold: the to-do exists (lock it `FOR UPDATE`), is not done, `due_on == row.for_date` and `("month" if due_is_month else "day") == row.stage`; the recipient is still its creator or assignee, an active member, and `sees` it; the recipient's local date is before `due_on`; the channel is still in `channels_for(user)`. Then:
- email: `Outgoing(EMAIL, user.email, subject, body)` from `render_email`;
- WhatsApp: `Outgoing(WHATSAPP, user.whatsapp_number, params=[name, title, date_text, org], template=whatsapp_template_for(KIND))`.

`render_email` copy (exact). `name` = `clean_name(display_name, "there")`; the title is collapsed to one line (`" ".join(title.split())`); `date_text` = `fmt_date(due_on)` for a day, `f"{MONTHS[m-1]} {year}"` for a month; `where` = `"{folder name} (Only me)"` or `"{folder name} ({project name})"`:

```
Subject (day):   To-do due tomorrow: {title}
Subject (month): To-do due next month: {title}

Hello {name},

{title}
Due: {date_text}
Folder: {where}
Organisation: {org}

Open your to-dos: {frontend_base_url}/todos

--
Automated message from countpanda.com
Change these alerts in your Profile: {frontend_base_url}/profile
```

`recurring_worker.run_forever`: add a block after the money-lent block, same try/except shape, calling `run_notifications()` and logging `"notifications sent: %s"`.

- [ ] **Step 1: Write the failing tests**

`tests/integration/test_todo_alerts.py`. Build the world like `_todo_world` in `tests/integration/test_reminders.py` (owner, admin, member editing project Home; shared folder). Fix the clock: `EVE = datetime(2027, 3, 9, 9, 0, tzinfo=UTC)` and to-dos due `2027-03-10`. Capture `mailer.deliver` (async fake) and `whatsapp.send_template` (async fake). Drive with `await run_notifications(t)` unless a test needs `produce` and `send_due` apart.

```python
async def test_creator_is_emailed_the_day_before_at_nine(env)
    # 08:59 -> nothing; 09:00 -> one mail to the creator; subject "To-do due tomorrow: Pay rent";
    # body contains "Due: 10 Mar 2027", "Automated message from countpanda.com", "/profile"
async def test_creator_and_assignee_each_told_once(env)          # 2 mails, one each; a second run adds none
async def test_creator_who_is_the_assignee_gets_one(env)
async def test_an_owner_who_neither_made_nor_has_it_gets_nothing(env)
async def test_month_todo_told_on_the_last_day_of_the_month_before(env)
    # due_on 2027-04-01, due_is_month; at 2027-03-31 09:00 -> subject "To-do due next month: ...", "Due: Apr 2027"
async def test_nothing_on_or_after_the_target_date(env)          # created at 2027-03-10 10:00 -> nothing
async def test_created_late_on_the_day_before_goes_at_the_next_run(env)   # created 18:00 on the 9th, run 18:15 -> sent
async def test_done_or_deleted_todo_is_cancelled(env)            # produce; tick done / delete via API; send_due -> cancelled, 0 mails
async def test_redated_todo_is_cancelled_and_alerted_for_the_new_date(env)
async def test_reassigned_todo_tells_the_new_assignee_only(env)
async def test_member_who_lost_the_project_is_not_told(env)
async def test_email_alert_switched_off_cancels_the_queued_one(env)       # set user.todo_alert_email=False after produce
async def test_nine_in_the_morning_local_time(env)
    # recipient time_zone "Asia/Kolkata": 03:29 UTC -> nothing; 03:30 UTC -> sent
async def test_an_unknown_time_zone_counts_as_utc(env)            # time_zone "Mars/Base"; 09:00 UTC -> sent, no exception
async def test_title_with_a_newline_or_link_stays_one_line(env)
    # title "Pay\nrent www.x.test" -> subject has no "\n"; WhatsApp params[1] has no "\n"
async def test_notes_are_never_in_a_message(env)                  # notes "NOTE-XYZ" absent from every mail and param
async def test_whatsapp_only_with_number_opt_in_and_switch_on(env)
    # settings whatsapp_enabled/token/phone id + whatsapp_templates {"todo_due": "todo_due_v1"}:
    # no opt-in -> 0 WhatsApp; opt-in -> 1 with template "todo_due_v1"; WhatsApp off -> nothing queued for it
async def test_removing_the_opt_in_cancels_queued_whatsapp(env)
async def test_rows_hold_no_message_text(env)                     # no column of any notification row contains the title
```

- [ ] **Step 2: Run to verify they fail**

Run: `PYTEST tests/integration/test_todo_alerts.py`
Expected: FAIL (ImportError `app.services.todo_alerts`).

- [ ] **Step 3: Implement** the interfaces and the worker block.

- [ ] **Step 4: Run to verify they pass**

Run: `PYTEST tests/integration/test_todo_alerts.py tests/integration/test_notifications.py tests/integration/test_reminders.py`
Expected: PASS (the morning email is unchanged).

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/todo_alerts.py backend/app/services/notification_kinds.py backend/app/services/recurring_worker.py backend/tests/integration/test_todo_alerts.py
git commit -m "feat(todos): alert the creator and assignee the day before a to-do is due, by email and WhatsApp"
```

---

### Task 4: Profile settings API and account erasure

**Files:**
- Modify: `backend/app/api/v1/me.py`, `backend/app/schemas/user.py`, `backend/app/api/webhooks.py`, `backend/tests/integration/test_account_deletion.py` (or wherever the deletion webhook test lives — find it with grep for `display_name=None`)
- Create: `backend/tests/integration/test_notification_settings.py`

**Interfaces:**
- Consumes: `normalize_phone` from `app.schemas.lending` (E.164 check `^\+[0-9]{8,15}$`); `whatsapp_ready` (Task 2); `todo_alerts.KIND` (Task 3).
- Produces:
  - `class NotificationSettings(BaseModel): whatsapp_number: str | None; whatsapp_opt_in: bool; todo_alert_email: bool; todo_alert_whatsapp: bool; whatsapp_available: bool`
  - `class NotificationSettingsIn(BaseModel)`: the first four, all optional; `whatsapp_number` validated by `normalize_phone` (blank → `None`).
  - `GET /me/notifications` and `PUT /me/notifications` (both `get_context`), returning `NotificationSettings`. `whatsapp_available = whatsapp_ready(todo_alerts.KIND)`.

Rules for PUT, applied to `ctx.user` with `exclude_unset`: a changed or removed number clears `whatsapp_opt_in_at`; `whatsapp_opt_in: true` without a number (after this update) → 422 `"add a WhatsApp number first"`; `true` sets `whatsapp_opt_in_at = now` only when it was unset; `false` clears it. The deletion webhook adds `whatsapp_number=None, whatsapp_opt_in_at=None` to its existing `.values(...)`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_defaults(env)                       # email True, whatsapp True, number None, opt_in False, whatsapp_available False
async def test_number_is_checked_and_normalised(env)   # "+91 98765 43210" -> "+919876543210"; "12345" -> 422
async def test_opt_in_needs_a_number(env)          # {"whatsapp_opt_in": true} with no number -> 422
async def test_new_number_needs_opt_in_again(env)  # opt in, then change number -> whatsapp_opt_in False
async def test_removing_the_number_stops_whatsapp(env)
async def test_switches_save(env)                  # {"todo_alert_email": false} -> False on GET
async def test_support_cannot_change_them(env)     # X-Act-As-Org product admin PUT -> 403 "Support access is read-only"
```
In the deletion test add: after the erase webhook, the user's `whatsapp_number` and `whatsapp_opt_in_at` are `None`.

- [ ] **Step 2: Run to verify they fail** — Run: `PYTEST tests/integration/test_notification_settings.py tests/integration/test_account_deletion.py`. Expected: FAIL (404 on `/me/notifications`; erase assertion).

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run to verify they pass** — same command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/v1/me.py backend/app/schemas/user.py backend/app/api/webhooks.py backend/tests/integration/test_notification_settings.py backend/tests/integration/test_account_deletion.py
git commit -m "feat(profile): WhatsApp number, opt-in and to-do alert switches; erased with the account"
```

---

### Task 5: Erased and closed recipients

**Files:**
- Modify: `backend/tests/integration/test_todo_alerts.py` (and code only if a test fails)

- [ ] **Step 1: Write the failing-or-guarding tests**

```python
async def test_an_erased_account_is_not_told(env)
    # produce for the creator; run the deletion webhook for them (email/number now None); send_due -> cancelled, 0 mails, no exception
async def test_a_member_removed_after_queuing_is_not_told(env)
    # produce; remove the assignee from the organisation via the members API; send_due -> their row cancelled
```

- [ ] **Step 2: Run** — `PYTEST tests/integration/test_todo_alerts.py -k "erased or removed"`. If they pass already (Task 3's `prepare` covers them), record that in the task report as "guard tests, passed on first run because Task 3's still-wanted check covers them" and continue; if they fail, fix `prepare` and re-run.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/integration/test_todo_alerts.py backend/app/services/todo_alerts.py
git commit -m "test(todos): erased and removed people are never alerted"
```

---

### Task 6: Profile section in the app

**Files:**
- Create: `frontend/src/components/NotificationSettings.tsx`, `frontend/src/components/__tests__/notificationSettings.test.tsx`
- Modify: `frontend/src/lib/api.ts`, `frontend/src/components/Profile.tsx`

**Interfaces:**
- Consumes: `GET/PUT /me/notifications` (Task 4).
- Produces in `api.ts`: `export interface NotificationSettings { whatsapp_number: string | null; whatsapp_opt_in: boolean; todo_alert_email: boolean; todo_alert_whatsapp: boolean; whatsapp_available: boolean }`; `wwApi.myNotifications(): Promise<NotificationSettings>`; `wwApi.setMyNotifications(body: Partial<Omit<NotificationSettings, 'whatsapp_available'>>): Promise<NotificationSettings>`.
- Produces: `export function NotificationSettings()` placed in `Profile.tsx` right after `<ReminderSetting />`.

Behaviour: hidden while `viewingAs` (as `ReminderSetting` does). A section `aria-label="To-do alerts"`, heading "To-do alerts", one line "The day before a to-do's date, its creator and the person it's for are told." Checkbox "Email me". When `whatsapp_available`: a "WhatsApp number" input prefilled from `me.phone` when the saved number is null, a "Save number" button, a checkbox "Send me notifications on WhatsApp" (disabled until a number is saved), and a checkbox "WhatsApp me" (disabled until opted in). When not available, no WhatsApp controls at all. A 422 shows its `detail` text under the number. Wrap mutation functions as `(body) => wwApi.setMyNotifications(body)`.

- [ ] **Step 1: Write the failing tests** (`notificationSettings.test.tsx`, following `statementLayouts.test.tsx` for render and API mocking; compare `aria-label` values directly, not through `querySelector` with special characters)

```ts
it('saves the email switch', ...)                  // untick "Email me" -> setMyNotifications({ todo_alert_email: false })
it('shows no WhatsApp controls while it is off', ...)   // whatsapp_available false -> no "WhatsApp number" input
it('prefills the number from the sign-in phone', ...)   // me.phone "+919800000000", saved number null -> input value
it('needs a saved number before opting in', ...)   // opt-in checkbox disabled with no saved number
it('shows the server message for a bad number', ...)    // 422 detail -> text visible
```

- [ ] **Step 2: Run to verify they fail** — PowerShell in `frontend/`: `npx vitest run src/components/__tests__/notificationSettings.test.tsx`. Expected: FAIL (module not found).

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run to verify they pass** — same, then `npx tsc -b --noEmit`. Expected: PASS, no type errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/api.ts frontend/src/components/NotificationSettings.tsx frontend/src/components/Profile.tsx frontend/src/components/__tests__/notificationSettings.test.tsx
git commit -m "feat(profile): to-do alert switches and WhatsApp opt-in"
```

---

### Task 7: Privacy notice

**Files:**
- Modify: `frontend/src/legal/pages.tsx`, `frontend/src/legal/legal.test.ts`

Exact additions (edit this non-ASCII file with node or Python, never PowerShell `Set-Content`):
- "Your profile in CountPanda" bullet: append `, and your WhatsApp number and when you agreed to WhatsApp notifications, if you add them` before its final full stop.
- "What we keep": new bullet `<li><strong>Notifications sent.</strong> A record of each to-do alert and automatic reminder: what it was about, when, and the email address or number it went to, never the message itself. Kept for 13 months.</li>`
- "Why we use it": in the list of emails add `to-do alerts the day before a to-do is due,` after `the morning reminder,`.
- "Who else can see it": new bullet after the mail server: `<li><strong>WhatsApp (Meta).</strong> If you turn on WhatsApp notifications, Meta delivers them and receives your number and the message.</li>`
- `UPDATED` → the release date (set at merge; use `2026-12-28` now and adjust if the release date differs).

- [ ] **Step 1: Write the failing test** — in `legal.test.ts` assert the rendered privacy text contains `"Notifications sent."`, `"Kept for 13 months."`, `"WhatsApp (Meta)."` and `"to-do alerts the day before"`.
- [ ] **Step 2: Run** — `npx vitest run src/legal/legal.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add frontend/src/legal/pages.tsx frontend/src/legal/legal.test.ts
git commit -m "docs(privacy): WhatsApp number, notification record kept 13 months, Meta for WhatsApp"
```

**Part A done:** run both full suites (backend `PYTEST -n 4`, frontend `npx vitest run --maxWorkers=4`, `npx tsc -b --noEmit`, `npm run build`). Part A can be reviewed, rehearsed and shipped before Part B starts.

---

# Part B — money-lent reminders on the queue

Behaviour that stays: stages (3 days before, on the day, weekly overdue up to 6), the 09:00 lender-local start, one automatic message per loan per channel per lender-local day, the per-organisation daily email cap (`settings.borrower_emails_per_day`), stop link, borrower WhatsApp consent, wording and footers.
Behaviour that changes (Ruling, from the spec's retry rule): a failed send is retried by the queue's rule (transient errors, up to 3 attempts at later runs) instead of "again on the same local day".

### Task 8: Money-lent producer and `prepare` on the queue

**Files:**
- Modify: `backend/app/services/lending_reminders.py`, `backend/app/services/notification_kinds.py`, `backend/app/services/recurring_worker.py`, `backend/tests/integration/test_lending_schedule.py`, `backend/tests/integration/test_lending_contacts.py`

**Interfaces:**
- Consumes: Task 2's queue API; existing `current_stage`, `lender_for`, `owed_for`, `is_stopped`, `clean_name`, `render`, `auto_footer`, `fmt_money`, `fmt_date`, `_day_bounds`.
- Produces: `KIND = "lending_reminder"`; `def dedupe_key(lending_id, due_on, stage, overdue_number, channel) -> str`; `async def produce(now) -> int`; `async def prepare(session, row, now) -> Outgoing | None`; registered in `notification_kinds.py`.
- Removes: `run_lending_reminders`, `_plan`, `_claim`, `_mark_failed`, `_Due`, `_existing`, `_is_stage_taken`, `AUTO_STAGE_INDEX` use, and the money-lent block in `recurring_worker.run_forever` (the notification block now covers it).

`produce` keeps `_plan`'s selection and checks but reads `notification` rows of `kind = 'lending_reminder'` where it read automatic `lending_reminder` rows: "already done" = the key exists (any status); "sent today" = any row for the loan and channel created in the lender's local day; the daily cap counts email rows created in today's UTC day. It queues with `send_at=now`, `user_id=lender.user_id`, `for_date=ln.due_on`, `stage`, `stage_number=overdue_number`. `prepare` locks the loan and returns `None` unless: not stopped, `reminder_mode == 'auto'`, `due_on == row.for_date`, still owed (> 0), a lender resolves, and the channel's contact is present (WhatsApp: `whatsapp_ready(KIND)`, phone and consent). Email → `Outgoing(EMAIL, contact_email, msg.subject, msg.text, reply_to=lender.email, from_name=f"{lender.name} via CountPanda")` with `footer=auto_footer(...)`; WhatsApp → params `[person, fmt_money(owed, currency), fmt_date(due_on), lender.name]`, `template=whatsapp_template_for(KIND)`.

- [ ] **Step 1: Adapt the tests first.** In `test_lending_schedule.py` and `test_lending_contacts.py`: call `run_notifications(now)` where they called `run_lending_reminders(now)`; the `_rows` helpers read `Notification` rows (`kind='lending_reminder'`) and expose `stage`, `overdue_number` (= `stage_number`), `channel`, `status`. Keep every behaviour assertion. Rewrite only the tests of same-day failure retries to the queue's rule, and list each rewritten test name in the task report. Add `test_a_stage_is_sent_once_across_two_runs_at_once` (`asyncio.gather` of two `run_notifications`).
- [ ] **Step 2: Run** — `PYTEST tests/integration/test_lending_schedule.py tests/integration/test_lending_contacts.py`. Expected: FAIL (`run_notifications` sends nothing for loans; no `lending_reminder` kind).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same plus `tests/test_lending_messages.py tests/integration/test_borrower_link.py tests/integration/test_notifications.py`. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add backend/app/services backend/tests/integration/test_lending_schedule.py backend/tests/integration/test_lending_contacts.py
git commit -m "feat(lending): automatic borrower reminders go through the notification queue"
```

---

### Task 9: History, next date, history migration, backup

**Files:**
- Create: `backend/migrations/versions/0040_lending_history_to_queue.py`
- Modify: `backend/app/api/v1/lendings.py`, `backend/app/services/backup.py`, `backend/tests/integration/test_lendings.py` (or the file holding history tests), `backend/tests/integration/test_backup_restore.py`, `backend/tests/integration/test_migrations.py`, the frontend component that lists a loan's reminders (find it with grep for `overdue_number` under `frontend/src`) and its test

**Interfaces:**
- Consumes: Task 8's `KIND`, `dedupe_key`.
- `_sent_stages`: reads email `notification` rows of the kind for the loan's current `due_on`; every status except `cancelled` counts as done.
- `_reminders` (history): manual `LendingReminder` rows (`how = 'manual'` only) plus non-cancelled `notification` rows of the kind, mapped to `ReminderRead(id, channel, how="auto", stage, overdue_number=stage_number, status, created_at)`, newest first, `MAX_HISTORY` in total. The frontend shows status `sending` as "Not confirmed" and `queued` as "Waiting".
- Migration `0040` (down_revision `0039_notification_queue`): copy automatic `lending_reminder` rows into `notification` (`kind='lending_reminder'`, `subject_id=lending_id`, key from `dedupe_key`'s format built in SQL, `status` as stored, `attempts=1`, `send_at=created_at`, `sent_at=created_at` when sent, `last_error=error`, `for_date=for_due_on`, `stage`, `stage_number=overdue_number`, `user_id` NULL, `to_address` NULL), `ON CONFLICT (dedupe_key) DO NOTHING`; it never inserts `queued`. Both tables have FORCE RLS and the migration role is not a superuser, so wrap the copy in `ALTER TABLE notification NO FORCE ROW LEVEL SECURITY` / `ALTER TABLE lending_reminder NO FORCE …` and put both back in the same transaction (the `0038` pattern). The old automatic rows stay in `lending_reminder` untouched. Downgrade: copy `notification` lending rows created after the upgrade back into `lending_reminder` as `how='auto'` (`ON CONFLICT DO NOTHING` on `uq_lending_reminder_auto_stage`) so the old code does not send a stage twice, then delete the kind's `notification` rows — same NO FORCE / FORCE wrapping.
- Backup: add `"notification"` to `TABLES` after `"lending_reminder"`, exporting only `kind = 'lending_reminder'` rows with status `sent` or `failed`; restore maps `subject_id` through the restore's id map, rebuilds `dedupe_key` with the new loan id, and clears `user_id` and `to_address`. To-do alert rows are never in a backup.

- [ ] **Step 1: Write the failing tests**

```python
async def test_history_lists_manual_and_automatic_reminders(env)   # one prepared + one queued-and-sent -> both, newest first
async def test_next_reminder_date_counts_queue_rows(env)            # after the "before" stage is sent, next_reminder_on moves to due_on
async def test_backup_keeps_money_lent_history_and_no_todo_alerts(env)   # restore -> lending rows present with new subject_id; no todo_due rows
def test_lending_history_copied_on_upgrade_and_back_on_downgrade(db_url)
    # seed lending_reminder auto rows (sent, failed) and a manual row at 0039; upgrade 0040 ->
    # notification has the 2 auto rows with matching stage/status and no queued row; manual not copied;
    # downgrade 0039 -> lending_reminder auto rows unchanged, no notification lending rows
```
Plus a frontend test: a history row with status `sending` reads "Not confirmed".

- [ ] **Step 2: Run** — `PYTEST tests/integration/test_lendings.py tests/integration/test_backup_restore.py tests/integration/test_migrations.py -k "history or backup or lending"` and the frontend test. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same. Expected: PASS.
- [ ] **Step 5: Commit**

```bash
git add backend/migrations/versions/0040_lending_history_to_queue.py backend/app/api/v1/lendings.py backend/app/services/backup.py backend/tests frontend/src
git commit -m "feat(lending): reminder history and next date read the queue; history copied on upgrade; backups keep it"
```

---

## Finish

- Both full suites green, `npx tsc -b --noEmit` clean, `npm run build` OK.
- One whole-branch review (money, privacy and messaging: heavy review applies).
- Rehearsal on a copy of production before any deploy: `alembic` up/down/up for 0039 (and 0040 for Part B); FORCE RLS on `notification`; `ww_system` has SELECT only on it; for 0040, the money-lent history count before and after matches.
- Nothing merged, deployed or pushed without the owner's yes. WhatsApp stays off until a Meta account exists; its templates must end with the CountPanda automated line.
