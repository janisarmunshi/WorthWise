# Notification queue Part B Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Money-lent reminders go through the notification queue, subscriptions get an "Assigned to" box and a day-before alert to their creator and assignee, and the sender sends money-lent first, then subscriptions, then to-dos.

**Architecture:** Each message type is a `Kind` in the registry of `app/services/notifications.py` (live since Part A); this plan adds a rank to `Kind`, a `lending_reminder` kind (moving `services/lending_reminders.py` onto the queue) and a `subscription_due` kind in a new `services/subscription_alerts.py` modelled on `services/todo_alerts.py`. Two migrations: `0040` copies money-lent history into `notification`; `0041` adds `recurring_entry.assignee_id` and two `app_user` alert switches.

**Tech Stack:** FastAPI, async SQLAlchemy, Postgres with FORCE RLS, Alembic; React + TanStack Query + Vitest.

**Spec:** `docs/superpowers/specs/2026-12-28-notification-queue-part-b-design.md` (builds on `docs/superpowers/specs/2026-12-27-notification-queue-design.md`). Tasks 2 and 3 restate Tasks 8 and 9 of `docs/superpowers/plans/2026-12-27-notification-queue.md`, which stay the detailed reference for the money-lent move.

## Global Constraints

- Ranks: `lending_reminder` 1, `subscription_due` 2, `todo_due` 3; unranked or unknown kinds last; then `send_at`, then `id`; `BATCH` stays 500.
- Retries unchanged: transient errors retried up to 3 attempts (owner decision 2026-12-28, timeouts included).
- Never twice: unique `dedupe_key`, claim-and-commit `sending` before delivery (unchanged).
- Subscription alert moment: 09:00 recipient-local on `next_due − 1`; key `subscription_due:{entry}:{next_due}:{user}:{channel}`.
- Every automated message ends with `Automated message from countpanda.com` (money-lent keeps `auto_footer`'s "…, sent for {lender}").
- Subscription email: from name `CountPanda`; subject `Subscription charged tomorrow: {name}`; never an account name.
- WhatsApp stays off in production; templates come from `settings.whatsapp_templates[kind]`.
- Privacy notice (`frontend/src/legal/pages.tsx`) changes in this same release; `UPDATED` is set at merge.
- No personal data from the owner's real files in code or tests; reviewers and builders never open Downloads or `.env`.
- Backend tests from `backend/`: `PYTEST` = `WW_TEST_DATABASE_URL="postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise" .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`. Frontend from `frontend/`, in PowerShell: `npx vitest run --maxWorkers=4 <paths>`, `npx tsc -b --noEmit`.

## Review Focus

1. Creator and assignee are the same person → exactly one alert per channel, not two (Task 5 `test_creator_who_is_assignee_gets_one_alert`).
2. "Skip" or "Run now" moves `next_due` after an alert was queued → the old alert is cancelled at send, the new date gets its own (Task 5 `test_skipping_moves_the_alert_to_the_new_date`).
3. A member who can open the project but lacks `transaction.create` → not offered in the picker, rejected by the server, never alerted (Task 4 `test_assignee_must_be_able_to_make_entries`, Task 5 `test_member_without_entry_permission_gets_none`).
4. One PATCH that changes kind away from Subscription and also sends an assignee → assignee ends empty (Task 4 `test_assignee_cleared_when_kind_changes_even_if_sent`).
5. A money-lent stage the old path sent before the upgrade is not sent again by the queue (Task 3 `test_stage_sent_before_upgrade_is_not_sent_again`).

---

### Task 1: Sending order by type rank

**Files:**
- Modify: `backend/app/services/notifications.py` (`Kind`, `send_due` query), `backend/app/services/notification_kinds.py`
- Test: `backend/tests/integration/test_notifications.py`

**Interfaces:**
- Produces: `Kind(name, produce, prepare, rank: int = 99)`; `def rank_order() -> ColumnElement` (a `case({name: rank …}, value=Notification.kind, else_=99)`); `send_due` orders by `rank_order(), Notification.send_at, Notification.id`. `todo_due` registered with rank 3.

- [ ] **Step 1: Write the failing tests** (register throwaway kinds in the test the way the file's existing guard tests do; restore `KINDS` afterwards)

```python
async def test_higher_rank_goes_first_when_more_is_due_than_one_batch(env, monkeypatch)
    # monkeypatch notifications.BATCH = 2; queue 2 rank-3 rows (older send_at) and 1 rank-1 row;
    # send_due(now) -> the rank-1 row is sent; exactly one rank-3 row is still queued
async def test_unknown_kind_goes_last(env, monkeypatch)
    # BATCH = 1; one row of an unregistered kind (older) and one rank-3 row -> the rank-3 row is sent first
```

- [ ] **Step 2: Run** — `PYTEST tests/integration/test_notifications.py -k "rank or unknown_kind_goes_last"`. Expected: FAIL (oldest first today).
- [ ] **Step 3: Implement** `rank` on `Kind`, `rank_order()`, the new `order_by`, and `rank=3` for `todo_due`.
- [ ] **Step 4: Run** — `PYTEST tests/integration/test_notifications.py tests/integration/test_todo_alerts.py`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(notifications): send by type rank, then oldest first"`

---

### Task 2: Money-lent reminders on the queue

Restates Task 8 of the Part A plan; that text is the reference for every helper named here.

**Files:**
- Modify: `backend/app/services/lending_reminders.py`, `backend/app/services/notification_kinds.py`, `backend/app/services/recurring_worker.py`, `backend/tests/integration/test_lending_schedule.py`, `backend/tests/integration/test_lending_contacts.py`

**Interfaces:**
- Consumes: Task 1's `Kind(..., rank)`; Part A's `queue`, `Outgoing`, `whatsapp_ready`, `whatsapp_template_for`, `run_notifications`.
- Produces: `KIND = "lending_reminder"`; `def dedupe_key(lending_id, due_on: date, stage: str, overdue_number: int | None, channel: str) -> str` returning `f"lending:{lending_id}:{due_on.isoformat()}:{stage}:{overdue_number or 0}:{channel}"`; `async def produce(now) -> int`; `async def prepare(session, row, now) -> Outgoing | None`; registered with `rank=1`.
- Removes: `run_lending_reminders`, `_plan`, `_claim`, `_mark_failed`, `_Due`, `_existing`, `_is_stage_taken`, and the money-lent block in `recurring_worker.run_forever`.

`produce` keeps `_plan`'s selection and checks but reads `notification` rows of this kind where it read automatic `lending_reminder` rows: "already done" = key exists (any status); "sent today" = any row for the loan and channel created in the lender's local day; the daily cap counts email rows created in today's UTC day. It queues `send_at=now`, `user_id=lender.user_id`, `for_date=ln.due_on`, `stage`, `stage_number=overdue_number`. `prepare` locks the loan and returns `None` unless: not stopped, `reminder_mode == 'auto'`, `due_on == row.for_date`, owed > 0, a lender resolves, and the channel's contact is present (WhatsApp: `whatsapp_ready(KIND)`, phone and consent). Email → `Outgoing(EMAIL, contact_email, subject, text + auto_footer, reply_to=lender.email, from_name=f"{lender.name} via CountPanda")`; WhatsApp → params `[person, fmt_money(owed, currency), fmt_date(due_on), lender.name]`, `template=whatsapp_template_for(KIND)`.

- [ ] **Step 1: Adapt the tests first.** Call `run_notifications(now)` where tests called `run_lending_reminders(now)`; `_rows` helpers read `Notification` rows (`kind='lending_reminder'`) exposing `stage`, `overdue_number` (= `stage_number`), `channel`, `status`. Keep every behaviour assertion; rewrite only same-day failure-retry tests to the queue's rule and list them in the ledger. Add `test_a_stage_is_sent_once_across_two_runs_at_once` (`asyncio.gather` of two `run_notifications`) and `test_money_lent_goes_before_todo_alerts` (BATCH=1, one due to-do alert queued earlier, one due loan stage → the loan email is sent first).
- [ ] **Step 2: Run** — `PYTEST tests/integration/test_lending_schedule.py tests/integration/test_lending_contacts.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same plus `tests/test_lending_messages.py tests/integration/test_borrower_link.py tests/integration/test_notifications.py`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(lending): automatic borrower reminders go through the notification queue"`

---

### Task 3: Money-lent history, next date, migration 0040, backup

Restates Task 9 of the Part A plan.

**Files:**
- Create: `backend/migrations/versions/0040_lending_history_to_queue.py` (down_revision `0039_notification_queue`)
- Modify: `backend/app/api/v1/lendings.py` (`_sent_stages` near line 90, `_reminders` near line 125), `backend/app/services/backup.py`, `frontend/src/components/MoneyLent.tsx` (`reminderLabel`), tests: `backend/tests/integration/test_lendings.py` (or whichever file holds history tests), `test_backup_restore.py`, `test_migrations.py`, a MoneyLent frontend test

**Interfaces:**
- Consumes: Task 2's `KIND`, `dedupe_key`.
- `_sent_stages`: email `notification` rows of the kind for the loan's current `due_on`; every status except `cancelled` counts.
- `_reminders`: manual `LendingReminder` rows (`how='manual'`) plus non-cancelled kind rows mapped to `ReminderRead(id, channel, how="auto", stage, overdue_number=stage_number, status, created_at)`, newest first, `MAX_HISTORY` total. Frontend: `queued` → "Waiting", `sending` → "Not confirmed".
- Migration: copy automatic `lending_reminder` rows into `notification` with the Task 2 key format built in SQL, status as stored, `attempts=1`, `send_at=sent_at=created_at` (sent only), `last_error=error`, `for_date=for_due_on`, `stage`, `stage_number=overdue_number`, `user_id`/`to_address` NULL, `ON CONFLICT (dedupe_key) DO NOTHING`, never `queued`. Wrap in `ALTER TABLE notification NO FORCE ROW LEVEL SECURITY` / `lending_reminder NO FORCE …` and restore FORCE in the same transaction (the `0038` pattern). Downgrade: copy kind rows created after the upgrade back as `how='auto'` (`ON CONFLICT DO NOTHING` on `uq_lending_reminder_auto_stage`), then delete the kind's `notification` rows, same wrapping.
- Backup: add `"notification"` after `"lending_reminder"`, exporting only `kind='lending_reminder'` rows with status `sent`/`failed`; restore maps `subject_id`, rebuilds `dedupe_key` with the new loan id, clears `user_id` and `to_address`. No `todo_due` or `subscription_due` rows ever.

- [ ] **Step 1: Write the failing tests**

```python
async def test_history_lists_manual_and_automatic_reminders(env)       # one prepared + one queued-and-sent -> both, newest first
async def test_next_reminder_date_counts_queue_rows(env)                # after "before" is sent, next_reminder_on moves to due_on
async def test_backup_keeps_money_lent_history_and_no_other_alerts(env) # restore -> lending rows with new subject_id; no todo_due/subscription_due rows
def test_lending_history_copied_on_upgrade_and_back_on_downgrade(db_url)
    # at 0039 seed auto rows (sent, failed) + a manual row; upgrade 0040 -> 2 kind rows, matching stage/status, none queued,
    # manual not copied; downgrade 0039 -> auto rows unchanged, no kind rows left
async def test_stage_sent_before_upgrade_is_not_sent_again(env)
    # a notification row copied as 'sent' for stage "before" -> run_notifications on that day sends nothing for the loan
```
Frontend: a history row with status `sending` reads "Not confirmed"; `queued` reads "Waiting".

- [ ] **Step 2: Run** — `PYTEST tests/integration/test_lendings.py tests/integration/test_backup_restore.py tests/integration/test_migrations.py -k "history or backup or lending or upgrade"` and the frontend test. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(lending): reminder history and next date read the queue; history copied on upgrade; backups keep it"`

---

### Task 4: "Assigned to" on subscriptions, alert switches, migration 0041

**Files:**
- Create: `backend/migrations/versions/0041_subscription_alerts.py` (down_revision `0040_lending_history_to_queue`)
- Modify: `backend/app/models/recurring_entry.py`, `backend/app/models/user.py`, `backend/app/schemas/recurring.py`, `backend/app/api/v1/recurring.py`, `backend/app/schemas/user.py`, `backend/app/api/v1/me.py`, `backend/app/services/backup.py`
- Create: `backend/app/services/entry_people.py`
- Test: `backend/tests/integration/test_recurring_assignee.py` (new), `test_notification_settings.py`, `test_migrations.py`, `test_backup_restore.py`

**Interfaces:**
- Migration: `recurring_entry.assignee_id` UUID NULL FK `app_user.id` `ON DELETE SET NULL`; `app_user.subscription_alert_email` and `subscription_alert_whatsapp` boolean NOT NULL server_default true. Downgrade drops all three.
- `entry_people.py`: `def can_see_entry(session, user: AppUser, member: HouseholdMember, project_id: uuid.UUID) -> bool` = member active, and `member_context(...)` has `transaction.create` and `can_access_project(project_id)`; `async def eligible_people(ctx, project_id) -> list[Person]` (sorted by name, names as `todos._name_of` gives them). Both Task 5 and the API use `can_see_entry`.
- API: `GET /recurring/people?project_id=` → `list[Person]` (requires `transaction.create` and access to that project, else 404). `RecurringIn.assignee_id: UUID | None = None`; `RecurringUpdate.assignee_id: UUID | None` (unset = unchanged). `RecurringRead` adds `assignee_id: UUID | None`, `assignee_name: str | None`, `assignee_has_access: bool`.
- Rules: an assignee is stored only when the resulting kind is `subscription`; otherwise it is set to NULL whatever was sent. A non-null assignee must pass `can_see_entry` for the entry's project → else 422 `"choose someone who can see this subscription"`. Changing project re-checks the stored assignee the same way.
- Settings: `NotificationSettings` and `NotificationSettingsIn` gain `subscription_alert_email`, `subscription_alert_whatsapp`; PUT `/me/notifications` saves them.
- Backup restore: `recurring_entry.assignee_id` → NULL (next to the existing `todo` `assignee_id` rule in `backup.py`).

- [ ] **Step 1: Write the failing tests**

```python
async def test_subscription_keeps_an_assignee_who_can_see_it(env)            # create kind=subscription, assignee=member -> read shows id, name, has_access True
async def test_assignee_must_be_able_to_make_entries(env)                     # member with project access but a role without transaction.create -> 422; not in /recurring/people
async def test_assignee_without_project_access_rejected(env)                  # -> 422
async def test_assignee_ignored_for_other_kinds(env)                           # kind=bill with assignee -> stored None
async def test_assignee_cleared_when_kind_changes_even_if_sent(env)           # PATCH {kind: "bill", assignee_id: member} -> None
async def test_assignee_who_lost_access_shows_without_access(env)             # remove project access -> read has_access False, id kept
async def test_people_lists_only_those_who_can_see(env)                        # /recurring/people -> owner + eligible member only
async def test_subscription_alert_switches_saved(env)                          # PUT /me/notifications {subscription_alert_email: False} -> GET shows False; defaults True
async def test_restore_empties_subscription_assignee(env)                      # backup -> restore -> assignee_id None
def test_subscription_alerts_upgrade_and_downgrade(db_url)                     # 0041 up: columns exist with defaults; down: gone
```

- [ ] **Step 2: Run** — `PYTEST tests/integration/test_recurring_assignee.py tests/integration/test_notification_settings.py tests/integration/test_backup_restore.py tests/integration/test_migrations.py -k "assignee or subscription"`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same plus `tests/integration/test_recurring*.py`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(recurring): Assigned to on subscriptions; subscription alert switches"`

---

### Task 5: Subscription alerts (`subscription_due`)

**Files:**
- Create: `backend/app/services/subscription_alerts.py`
- Modify: `backend/app/services/notification_kinds.py`
- Test: `backend/tests/integration/test_subscription_alerts.py` (new)

**Interfaces:**
- Consumes: Task 4's `can_see_entry`, `assignee_id`, switches; `todo_alerts.local_now`, `todo_alerts.SEND_HOUR`, `todo_alerts.FOOTER`, `todo_alerts.one_line`; `reminders.entry_amount`; `lending_reminders.fmt_money`, `fmt_date`.
- Produces: `KIND = "subscription_due"`; `def dedupe_key(entry_id, next_due: date, user_id, channel: str) -> str`; `def channels_for(user) -> list[str]` (email when `subscription_alert_email` and an email; WhatsApp when `subscription_alert_whatsapp`, opted in, number set, `whatsapp_ready(KIND)`); `def render_email(name, title, amount_text: str | None, charge_on: date, project: str, org: str) -> tuple[str, str]`; `produce`, `prepare`; registered with `rank=2`.
- `produce`: entries with `kind='subscription'`, `active`, `next_due` in [UTC today−1, UTC today+2], in active organisations; recipients = `{created_by, assignee_id} − {None}`, each active member passing `can_see_entry`; queue when local time ≥ 09:00 on `next_due − 1` and local date < `next_due`; `send_at=now`, `for_date=next_due`, `user_id`.
- `prepare`: lock the entry; `None` unless it exists, is active, `kind=='subscription'`, `next_due == row.for_date`, the user is still creator or assignee, active member, passes `can_see_entry`, local date < `next_due`, channel still in `channels_for`. Email body lines, exactly:

```
Hello {name},

{title}
Amount: {amount}          <- line left out when entry_amount is None
Charged on: {fmt_date(next_due)}
Project: {project}
Organisation: {org}

See your subscriptions: {base}/recurring

--
Automated message from countpanda.com
Change these alerts in your Profile: {base}/profile
```
  `from_name="CountPanda"`. WhatsApp params `[name, title, amount or "not set", fmt_date(next_due), org]`, `template=whatsapp_template_for(KIND)`.

- [ ] **Step 1: Write the failing tests**

```python
async def test_creator_and_assignee_each_get_one_email_the_day_before(env)    # 09:00 local on next_due-1 -> 2 sent rows, one per person
async def test_creator_who_is_assignee_gets_one_alert(env)                    # -> 1 row per channel
async def test_not_before_nine_local(env)                                      # 08:59 local -> nothing queued
async def test_member_without_entry_permission_gets_none(env)                 # assignee whose role later loses transaction.create -> cancelled
async def test_lost_project_access_cancels(env)                                # queued, then access removed -> cancelled
async def test_skipping_moves_the_alert_to_the_new_date(env)                   # queued for D, skip -> D row cancelled; new next_due gets its own key
async def test_inactive_or_non_subscription_gets_none(env)                     # active=False, or kind changed to bill -> none / cancelled
async def test_switched_off_email_cancels(env)                                 # subscription_alert_email False after queuing -> cancelled
async def test_amount_line_left_out_when_not_fixed(env)                        # draft entry with blank amounts -> no "Amount:" line
async def test_email_never_names_an_account(env)                               # account names absent from subject and body
async def test_footer_and_profile_link(env)                                    # body ends with the two footer lines; from_name CountPanda
async def test_charge_date_arrived_cancels(env)                                # recipient's local date == next_due at send -> cancelled
```

- [ ] **Step 2: Run** — `PYTEST tests/integration/test_subscription_alerts.py`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same plus `tests/integration/test_notifications.py tests/integration/test_todo_alerts.py`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat(subscriptions): alert the creator and assignee the day before the charge"`

---

### Task 6: Screens: Assigned to, subscription list, Profile switches

**Files:**
- Modify: `frontend/src/lib/api.ts` (`RecurringEntry`, `RecurringPayload`, `NotificationSettings*`, `wwApi.recurringPeople`), `frontend/src/lib/recurring.ts` (`Schedule.assigneeId`, `recurringBody`), `frontend/src/components/RepeatPanel.tsx`, the edit form `Recurring.tsx` renders (its `onSave` near line 159), `frontend/src/components/Subscriptions.tsx`, `frontend/src/components/NotificationSettings.tsx`
- Test: `frontend/src/components/__tests__/subscriptionAssignee.test.tsx` (new), `notificationSettings.test.tsx`

**Interfaces:**
- Consumes: Task 4's `GET /recurring/people?project_id=`, `assignee_id`, `assignee_name`, `assignee_has_access`, settings fields.
- `wwApi.recurringPeople(projectId: string) => Promise<{ user_id: string; name: string }[]>`; query key includes the signed-in person and project.
- "Assigned to" select (`aria-label="Assigned to"`) appears only when kind is Subscription; options "Nobody" + people; a stored assignee without access shows as `{name} (no access)`. Changing kind away clears it in the form.
- Subscriptions list shows `Assigned to {name}` when set.
- Profile: a "Subscription alerts" section after "To-do alerts" with "Email me" and "WhatsApp me" (same disabled rules as to-dos); aria-labels `Email me about subscriptions`, `WhatsApp me about subscriptions`.

- [ ] **Step 1: Write the failing tests**

```tsx
it('shows Assigned to only for subscriptions')          // kind general -> no select; Subscription -> select with Nobody + people
it('sends the chosen assignee')                         // pick a person -> createRecurring body has assignee_id
it('marks an assignee without access')                  // entry with assignee_has_access false -> option text "(no access)"
it('lists the assignee on the subscriptions screen')    // "Assigned to Asha"
it('saves the subscription email switch')               // untick -> setMyNotifications({ subscription_alert_email: false })
```

- [ ] **Step 2: Run** — `npx vitest run --maxWorkers=4 src/components/__tests__/subscriptionAssignee.test.tsx src/components/__tests__/notificationSettings.test.tsx`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — same, then `npx tsc -b --noEmit`. Expected: PASS, clean.
- [ ] **Step 5: Commit** — `git commit -m "feat(web): Assigned to on subscriptions; subscription alert switches on Profile"`

---

### Task 7: Privacy notice

**Files:**
- Modify: `frontend/src/legal/pages.tsx`, `frontend/src/legal/legal.test.ts`

Wording (exact):
- "Notifications sent" bullet: `A record of each to-do alert, subscription alert and automatic money-lent reminder: what it was about, when, and the email address or number it went to, never the message itself. Kept for 13 months.`
- The emails-you-can-turn-on-or-off list adds `subscription alerts the day before a subscription is charged` after the to-do alerts item.

- [ ] **Step 1: Write the failing test** — in `legal.test.ts`, the privacy page contains `subscription alert and automatic money-lent reminder` and `the day before a subscription is charged`.
- [ ] **Step 2: Run** — `npx vitest run src/legal`. Expected: FAIL.
- [ ] **Step 3: Implement.** Leave `UPDATED` alone (set at merge).
- [ ] **Step 4: Run** — same. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "docs(privacy): subscription alerts and money-lent reminders in the notification record"`

---

## Finish

- Both full suites green (backend in one sitting with the PC kept awake), `npx tsc -b --noEmit` clean, `npm run build` OK.
- One whole-branch review on the most capable model (money, privacy and messaging).
- Rehearsal on a copy of production before deploy: alembic up/down/up for 0040 and 0041; money-lent history count before and after matches; no `queued` rows created; FORCE RLS on `notification`; `ww_system` SELECT only on `notification`.
- Nothing merged, deployed or pushed without the owner's yes.
