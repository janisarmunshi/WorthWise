# Notification Centre (Bell) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A bell in CountPanda with a per-person message list (personal alerts, service notices, offers), fed by a new superuser-only Announcements page in the authYantra console.

**Architecture:**
- **Console messages:** authYantra stores them and pushes them to CountPanda over the existing signed webhook. CountPanda stores each one once, with a read record per person.
- **Personal alerts:** these are a new `inapp` channel in CountPanda's existing notification queue. The text is made when the list is read, under the reader's own access rules.

**Tech Stack:**
- CountPanda: FastAPI, async SQLAlchemy, Alembic, Postgres RLS; React 19, Vite, Tailwind, Vitest.
- authYantra: FastAPI auth-service with its own Alembic; React console in `ui/` (react-router, Vitest).

**Spec:** `docs/superpowers/specs/2027-01-01-notification-centre-design.md`. Read it first; the section numbers (§) below refer to it.

## Global Constraints

- **Two repos, two branches:**
  - `notification-centre` in `c:\Janisar\Projects\MarketMantra\wothWise` (Tasks 1–9).
  - `announcements` in `c:\Janisar\Projects\MarketMantra\authYantra` (Tasks 10–13).
  - No merge, push or deploy without the owner's yes.
- **authYantra:** never touch untracked `*.pptx`, `auth-service/scripts/update_worthwise_client.py`, `nginx/`; keep `envAuth/`.
- **Subagents:** never open a Downloads folder or read any `.env` file.
- **Who may send:** only platform superusers (`AuthService.is_super_user`, via `routes/admin.py::_require_super`). An org-admin check is never enough: every CountPanda household is an authYantra org.
- **Message limits:**
  - `kind` is `service` | `promo`.
  - `title` is 1–80 chars, `body` 1–500 chars, plain text.
  - `link_url` is optional, must be `https://` with host exactly `countpanda.com`.
  - `link_label` is 1–30 chars and required iff `link_url` is set.
  - `show_until` must be after `show_from`.
- **Event names and payloads:**
  - `announcement.published` carries `{id, kind, title, body, link_url, link_label, show_from, show_until, published_at}`.
  - `announcement.withdrawn` carries `{id, withdrawn_at}`.
  - CountPanda answers **200 `{"accepted": "<id>"}`** once stored, and 400 on a validation failure.
- **Delivery status** (authYantra):
  - Values: `not_sent` | `sending` | `delivered` | `failed`.
  - Only a 200 whose JSON `accepted` equals the id counts as delivered; a 204 is a failure.
  - A `sending` row older than 10 minutes shows as "Delivery unknown".
- **Unread count:** unread in-app alerts plus unread service notices. Promotions never count.
- **Ageing:**
  - An in-app alert stops showing 30 days after its `send_at`.
  - An announcement without `show_until` stops showing 90 days after `show_from`.
- **Queueing:** an `inapp` row is queued with the same `send_at` as the email row and its own dedupe key. No bell rows for alerts queued before the release.
- **Alert settings:** new `app_user` columns `todo_alert_inapp` and `subscription_alert_inapp`, server default `true`. `promo_off_at` is a nullable timestamp.
- **Who can read:** the `/me/inbox*` routes refuse nominee and acting-as sessions with 403. Alerts show for the token's current household only; announcements show everywhere.
- **Time zone:** IANA names validated with `zoneinfo`. When it's empty, the app saves the browser zone once after sign-in.
- **Copy:**
  - Empty panel: "Nothing new. Alerts and notices from CountPanda will show here."
  - Bell label: `Notifications, N unread`.
  - Badge: capped at `99+`, hidden at 0.
  - Publish confirmation says "goes to all CountPanda users".
- **Release rules:** privacy notice updated and `LEGAL_UPDATED` bumped in the same release. The features board moves the in-app notification centre from Planned to Built.
- **Editing CRLF files:** use the repo's normalise-then-restore approach; don't flip line endings of whole files.

## Review Focus

1. **Two deliveries of the same publish, or a withdrawal arriving first.** The row must end in the right state (no resurrection) and there must be no duplicate rows. This is pinned in Task 2.
2. **A person in two households.** Alerts from household B must not show while they're in household A, but announcements read in A stay read in B. This is pinned in Task 5.
3. **The bell while signed in as a nominee, or while support acts as the household.** It must not render or call the API at all, and the API answers 403 regardless. This is pinned in Tasks 5 and 7.
4. **A promotion link that was valid when sent, and later a `link_url` like `https://countpanda.com.evil.io/`.** It's rejected on both sides: exact host match, not prefix. This is pinned in Tasks 2 and 10.
5. **An authYantra restart mid-retry.** The row left in `sending` shows "Delivery unknown" after 10 minutes and Resend works. This is pinned in Task 11.

---

## CountPanda (`wothWise`, branch `notification-centre`)

Backend test command (Git Bash, from `backend/`):
`WW_TEST_DATABASE_URL="postgresql+asyncpg://worthwise:worthwise@127.0.0.1:5442/worthwise" .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider <path>`

Frontend test command (PowerShell, from `frontend/`): `npx vitest run <path>`

### Task 1: Schema for announcements, in-app rows and preferences

**Files:**
- Create: `backend/migrations/versions/0043_notification_centre.py`
- Create: `backend/app/models/announcement.py` (`Announcement`, `AnnouncementRead`)
- Modify: `backend/app/models/notification.py` (`CHANNELS`, `channel_known`, `read_at`)
- Modify: `backend/app/models/user.py` (`todo_alert_inapp`, `subscription_alert_inapp`, `promo_off_at`)
- Modify: `backend/app/models/__init__.py`
- Test: `backend/tests/integration/test_migrations.py`, new `backend/tests/integration/test_announcement_tables.py`

**Interfaces:**
- Produces: the `Announcement` columns:
  - `id` (UUID pk, no default: it's the authYantra id), `kind`, `title`, `body`, `link_url`, `link_label`;
  - `show_from`, `show_until`, `published_at`, `withdrawn_at` (timestamptz);
  - `received_at` (server default now).
- Produces: `AnnouncementRead(user_id → app_user.id ON DELETE CASCADE, announcement_id → announcement.id ON DELETE CASCADE, read_at)`, pk `(user_id, announcement_id)`.
- Produces: `Notification.read_at: datetime | None`; `CHANNELS = ("email", "whatsapp", "inapp")`.
- Produces: `AppUser.todo_alert_inapp: bool`, `AppUser.subscription_alert_inapp: bool`, `AppUser.promo_off_at: datetime | None`.
- For a withdrawn placeholder, `kind`, `title` and `body` may be null. Add a check: `withdrawn_at IS NOT NULL OR (kind IN ('service','promo') AND title IS NOT NULL AND body IS NOT NULL)`.

- [ ] **Step 1: Write failing tests.** In `test_announcement_tables.py`:
  - `test_inapp_channel_allowed`: insert a `notification` row with `channel='inapp'` and it succeeds.
  - `test_unknown_channel_rejected`: `channel='sms'` raises `IntegrityError`.
  - `test_user_flags_default_true`: a new `app_user` has both `*_inapp` true and `promo_off_at` null.
  - `test_announcement_read_is_per_user`: two read rows for one announcement and two users are both stored; a duplicate `(user, announcement)` raises.
  - `test_ww_app_can_select_announcement`: selecting on the RLS (`ww_app`) session with no household GUCs returns rows.
- [ ] **Step 2: Run.** Expected: FAIL (no table or column).
- [ ] **Step 3: Write migration `0043_notification_centre`.**
  - `down_revision="0042_debt_reminders"`.
  - Create both tables without RLS. Give `ww_app` SELECT, INSERT, UPDATE on `announcement`, and SELECT, INSERT, UPDATE, DELETE on `announcement_read`, matching how `token_revocation` is granted.
  - Drop and recreate `channel_known` with `inapp`. Add `notification.read_at` and the three `app_user` columns.
  - Don't add either new table to `HOUSEHOLD_SCOPED_TABLES`.
  - Downgrade reverses everything, first deleting `inapp` rows so the old constraint can return.
- [ ] **Step 4: Run the task tests, plus `test_migrations.py` and `test_notification_rls.py`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): tables for announcements, read records and in-app alerts`.

### Task 2: Webhook receives announcements

**Files:**
- Modify: `backend/app/api/webhooks.py` (two handlers plus the docstring list of effects)
- Create: `backend/app/services/announcements.py` (validation and upsert)
- Test: `backend/tests/integration/test_webhook_receiver.py` (use its `_signed_delivery`)

**Interfaces:**
- Produces: `validate_published(data: dict) -> dict` (raises `ValueError` with a short reason).
- Produces: `async def store_published(session, data: dict) -> None`.
- Produces: `async def store_withdrawn(session, announcement_id: uuid.UUID, withdrawn_at: datetime) -> None`.
- Produces: `ALLOWED_LINK_HOST = "countpanda.com"`.

- [ ] **Step 1: Write failing tests:**
  - `test_published_stored_and_acknowledged`: the response is 200 with `{"accepted": id}` and the row matches the payload.
  - `test_published_twice_one_row`.
  - `test_withdrawn_before_published_stays_withdrawn`: withdrawn, then published, leaves `withdrawn_at` set and the item never listed.
  - `test_withdrawn_unknown_creates_placeholder`.
  - `test_link_host_must_match_exactly`: each of `http://countpanda.com/x`, `https://countpanda.com.evil.io/`, `https://evil.io/?countpanda.com` and `https://www.countpanda.com/` gets 400 and nothing is stored. `https://countpanda.com/loans/` is accepted.
  - `test_limits`: a title of 81 chars gives 400; `link_url` without `link_label` gives 400; `show_until <= show_from` gives 400; a kind of `news` gives 400.
  - `test_bad_signature_stores_nothing`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Parse the host with `urllib.parse.urlsplit` and compare `scheme == "https"` and `hostname == ALLOWED_LINK_HOST`, with no port and no userinfo.
  - The upsert is `ON CONFLICT (id) DO UPDATE` and never clears an existing `withdrawn_at`.
  - The handlers return `JSONResponse({"accepted": str(id)}, 200)`. Other events keep their current responses.
  - Write on the same session path `webhooks.py` already uses for `token_revocation`.
- [ ] **Step 4: Run the task tests.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): receive announcements from authYantra`.

### Task 3: The `inapp` channel in the alert queue

**Files:**
- Modify: `backend/app/services/notifications.py`:
  - `INAPP = "inapp"`;
  - `Kind.render_inapp`;
  - `_deliver` skips `inapp`;
  - `forget_person` also deletes `announcement_read`.
- Modify: `backend/app/services/todo_alerts.py` and `backend/app/services/subscription_alerts.py` (`channels_for`, `prepare`).
- Modify: `backend/app/services/backup.py` (the `notification` export leaves out `channel='inapp'`).
- Test: `backend/tests/integration/test_todo_alerts.py`, `test_subscription_alerts.py`, `test_notifications.py`, `test_account_deletion.py`, `test_backup_restore.py`

**Interfaces:**
- Produces: `@dataclass InAppItem(title: str, body: str, link_path: str | None)` in `notifications.py`.
- Produces: the new `Kind` field `render_inapp: Callable[[AsyncSession, Notification, datetime], Awaitable[InAppItem | None]] | None = None`.
- Produces: `channels_for(user)` in both alert modules now appends `INAPP` when `user.todo_alert_inapp` / `user.subscription_alert_inapp` is set. No email address is needed for it.
- `prepare` for an `inapp` row returns `Outgoing(INAPP, None, subject, body)` after the same checks. `_deliver` does nothing for it, so the worker marks it `sent`.

- [ ] **Step 1: Write failing tests:**
  - `test_inapp_row_queued_with_email`: a user with both channels gets two rows with the same `send_at` and different `dedupe_key`s.
  - `test_inapp_only_user_without_email`: a user with no email but in-app on gets one `inapp` row.
  - `test_inapp_row_marked_sent_without_mail`: after `run_notifications`, the row is `sent` and the fake mailer received nothing for it.
  - `test_inapp_off_no_row`.
  - `test_kolkata_alert_time`: for a user with `time_zone="Asia/Kolkata"`, `produce` at 03:29 UTC on the alert day queues nothing, and at 03:31 UTC queues the rows.
  - `test_backup_excludes_inapp_rows`.
  - `test_forget_person_removes_read_records`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement as in Interfaces.** Register no `render_inapp` yet (Task 4).
- [ ] **Step 4: Run the listed test files.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): in-app channel in the alert queue`.

### Task 4: In-app text for to-do and subscription alerts

**Files:**
- Modify: `backend/app/services/todo_alerts.py`, `backend/app/services/subscription_alerts.py`, `backend/app/services/notification_kinds.py`
- Test: `backend/tests/integration/test_inapp_render.py` (new)

**Interfaces:**
- Consumes: `InAppItem`, `Kind.render_inapp` (Task 3).
- Produces: `todo_alerts.render_inapp(session, row, now) -> InAppItem | None`, with the same signature in `subscription_alerts`.
  - Returns `None` when the subject is gone, when the to-do is done, or when the entry's `next_due` no longer equals `row.for_date` (paid or moved on).
  - Also `None` when the reader is no longer a member or can no longer see the folder or project.
  - The due-date-passed check in `prepare` doesn't apply here: the item stays until the 30-day ageing.
- Factor the shared checks out of `prepare` into `_current(session, row) -> tuple[...] | None` in each module, so `prepare` and `render_inapp` can't drift apart.
- Text:
  - to-do: `title = "To-do due {date_text}"`, `body = one_line(todo.title) + " · " + where`, `link_path = "/todos"`.
  - subscription: `title = "{entry.name} due {fmt_date(next_due)}"`, `body = amount or "Amount not set"`, `link_path = "/subscriptions"`.
  - Check the real tab keys in `frontend/src/App.tsx` `TABS` and use them.

- [ ] **Step 1: Write failing tests:**
  - `test_todo_item_text`.
  - `test_todo_done_hides_item`.
  - `test_todo_moved_to_only_me_of_other_person_hides_item`: the reader loses sight of the folder, so the result is `None`.
  - `test_subscription_paid_hides_item`: `next_due` has advanced, so `None`.
  - `test_subscription_project_access_removed_hides_item`.
  - `test_item_survives_due_date`: `now` is 3 days after due and the item is still returned.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement, and pass `render_inapp=` in both `register(Kind(...))` calls.**
- [ ] **Step 4: Run `test_inapp_render.py`, `test_todo_alerts.py`, `test_subscription_alerts.py`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): in-app text for to-do and subscription alerts`.

### Task 5: Inbox service and API

**Files:**
- Create: `backend/app/services/inbox.py`
- Create: `backend/app/api/v1/inbox.py` (register it in the v1 router the way `me.py` is)
- Create: `backend/app/schemas/inbox.py`
- Test: `backend/tests/integration/test_inbox.py`

**Interfaces:**
- Consumes: `Announcement`, `AnnouncementRead` (Task 1); `KINDS[...].render_inapp` (Task 4); `refuse_nominee` and `refuse_acting` from `app/services/todo_access.py`.
- Produces these routes:
  - `GET /me/inbox?before=<cursor>&limit=<1..50, default 30>` returns `{items: InboxItem[], next: str | None}`.
  - `GET /me/inbox/count` returns `{unread: int}`.
  - `POST /me/inbox/read` takes `{items: [{source, id}]}` or `{all: true}` and returns 204.
- Produces `InboxItem`: `{id, source: "alert"|"announcement", kind, title, body, link_url, link_label, at, read, pinned}`.
  - For an alert, `link_url` is its `link_path` and `link_label` is `"Open"`.
  - `pinned` is true for a `service` announcement currently inside its show window.
- Order: pinned first, then `at` descending. The cursor is opaque (`at` plus id); its format is the builder's call.
- Selection rules (spec §6.4, with the Global Constraints ageing):
  - Announcements: not withdrawn, `show_from <= now`, and `show_until > now`, or `show_until` is null and `show_from > now - 90 days`. Promotions are left out when `promo_off_at` is set.
  - Alerts: `channel='inapp'`, `status='sent'`, `user_id = me`, the current household, `send_at > now - 30 days`. Drop an item when `render_inapp` returns `None`.
- `mark all` marks every item the list would return now, no more.

- [ ] **Step 1: Write failing tests:**
  - `test_member_sees_only_own_alerts`: A and B in one household, each with an in-app alert; each sees one.
  - `test_nominee_and_acting_get_403`: all three routes, both kinds of session.
  - `test_other_household_alerts_hidden_announcement_read_everywhere`: a read in household A is still read in household B.
  - `test_promo_hidden_when_off_and_never_counted`: a promo plus a service notice, both unread, gives `unread == 1`; with `promo_off_at` set, the promo isn't listed.
  - `test_outside_window_hidden`: covers future `show_from`, past `show_until`, and no `show_until` with `show_from` 91 days ago.
  - `test_alert_older_than_30_days_hidden`.
  - `test_withdrawn_hidden`.
  - `test_pinned_service_first`.
  - `test_mark_read_and_all`.
  - `test_paging_cursor`: 35 items give 30, then 5, then `next` null.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** `list_items(ctx, now, before, limit)`, `unread_count(ctx, now)`, and `mark_read(ctx, now, items | all)`. Announcement tables are read with an explicit `user_id == ctx.user.id` filter.
- [ ] **Step 4: Run `test_inbox.py`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): inbox API`.

### Task 6: Settings API: in-app switches, offers, time zone

**Files:**
- Modify: `backend/app/schemas/user.py` (`NotificationSettings`, `NotificationSettingsIn`, `UserRead`)
- Modify: `backend/app/api/v1/me.py`
- Test: `backend/tests/integration/test_notification_settings.py`

**Interfaces:**
- `NotificationSettings` and `NotificationSettingsIn` gain `todo_alert_inapp`, `subscription_alert_inapp` and `promo_messages: bool`. `promo_messages` is true when `promo_off_at` is null; setting it false stamps `promo_off_at = now`.
- New `PUT /me/time-zone {time_zone: str}` returns `{time_zone}`. A name `ZoneInfo` can't load, or a folder name such as `America`, gives 422.
- `UserRead` gains `time_zone: str | None`.
- `POST /me/inbox/promo-off` returns 204. It's the "Don't show offers" link and sets `promo_off_at`. Put it in `inbox.py` (Task 5's router).

- [ ] **Step 1: Write failing tests:**
  - `test_inapp_flags_round_trip`.
  - `test_promo_toggle_stamps_time`.
  - `test_time_zone_valid_saved`: `Asia/Kolkata`.
  - `test_time_zone_invalid_422`: `Mars/Base`, `America`, and an empty string.
  - `test_me_returns_time_zone`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `test_notification_settings.py` and `test_inbox.py`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): settings for in-app alerts, offers and time zone`.

### Task 7: The bell and panel (frontend)

**Files:**
- Create: `frontend/src/components/bell/Bell.tsx`, `frontend/src/components/bell/InboxPanel.tsx`
- Modify: `frontend/src/lib/api.ts` (`inbox`, `inboxCount`, `markInboxRead`, `promoOff`, and the types)
- Modify: `frontend/src/App.tsx` (render `<Bell />` in the signed-in header at about line 224, left of the profile menu)
- Test: `frontend/src/components/bell/__tests__/Bell.test.tsx`

**Interfaces:**
- Consumes: the routes from Tasks 5 and 6.
- Produces: `<Bell />` with no props. It reads the session context the header already has.
  - It renders nothing for a nominee or acting-as session (use the same flags the header already uses to hide owner-only controls).
- Refreshing: on mount, every 300 000 ms while `document.visibilityState === 'visible'`, and on `visibilitychange` to visible.
- The panel:
  - It's a popover on desktop and full screen below the `sm` breakpoint. It traps focus and Esc closes it.
  - Opening it doesn't mark anything read. Clicking an item marks that item read and follows its link. "Mark all read" marks all.
  - A promotional item shows "Don't show offers", which calls `promoOff` and removes promotions from the list.
  - "Load more" uses `next`.
  - There's an icon per kind: alert, service, offer.
  - The style follows the existing header and passbook look, in light and violet dark mode.

- [ ] **Step 1: Write failing tests:**
  - `badge hidden at 0, shows 7, shows 99+ at 120`.
  - `aria-label reads "Notifications, 7 unread"`.
  - `opening does not call markInboxRead; clicking an item does`.
  - `empty state text`, matching the Global Constraints copy exactly.
  - `pinned service notice renders first`.
  - `not rendered for nominee or acting-as`: the API is never called.
  - `Don't show offers hides promo items`.
  - `Esc closes and returns focus to the bell`.
- [ ] **Step 2: Run** `npx vitest run src/components/bell`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the bell tests, then `npx tsc -b --noEmit`.** Expected: PASS, with no type errors.
- [ ] **Step 5: Commit** `feat(bell): bell icon and message panel`.

### Task 8: Preferences screen: in-app switches, offers, time zone

**Files:**
- Modify: `frontend/src/components/NotificationSettings.tsx`
- Create: `frontend/src/components/TimeZoneSetting.tsx`
- Modify: `frontend/src/lib/api.ts` (`setTimeZone`; settings types)
- Modify: the signed-in bootstrap where `/me` is loaded: save the browser zone once when `time_zone` is null.
- Test: `frontend/src/components/__tests__/NotificationSettings.test.tsx`, new `TimeZoneSetting.test.tsx`

**Interfaces:**
- Consumes: Task 6.
- The in-app switch sits next to email for "To-do due" and "Subscription due". The "Show offers from CountPanda" switch follows.
- `TimeZoneSetting`:
  - A searchable select over `Intl.supportedValuesOf('timeZone')`, falling back to a short built-in list if it's unavailable.
  - The helper text under it reads: "Alerts arrive at 9 am in this time zone."
- The auto-save sends `Intl.DateTimeFormat().resolvedOptions().timeZone` once when `/me` returns a null `time_zone`. It never overwrites a set value, and a failure is silent.

- [ ] **Step 1: Write failing tests:**
  - `in-app switches save`.
  - `offers switch saves promo_messages false`.
  - `time zone picker saves Asia/Kolkata`.
  - `auto-save runs once only when time_zone is null`: it isn't called when the value is set.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run these tests and `npx tsc -b --noEmit`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(bell): preferences for in-app alerts, offers and time zone`.

### Task 9: Privacy notice, features board, full CountPanda checks

**Files:**
- Modify: `frontend/src/legal/pages.tsx`, `frontend/src/legal/paths.ts` (`LEGAL_UPDATED` is the release date)
- Modify: the features board data (in-app notification centre moves from Planned to Built; find the tile by searching "notification")
- Test: the existing legal and features tests. Add `privacy notice mentions in-app messages, offers switch and time zone`.

- [ ] **Step 1: Write the failing test** for the privacy text. It must assert these phrases:
  - "in-app messages";
  - "switch off offers";
  - "time zone";
  - "authYantra sends general messages but never sees who read them".
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Edit the notice per spec §6.7, bump `LEGAL_UPDATED`, and flip the tile.** Update any count test on built/planned tiles to match.
- [ ] **Step 4: Full checks:**
  - frontend: `npx vitest run --maxWorkers=4`, `npx tsc -b --noEmit`, `npm run build`;
  - backend: the full pytest run (about 20 minutes, in the background).

  Expected: all green.
- [ ] **Step 5: Commit** `feat(bell): privacy notice and features board for the notification centre`.

---

## authYantra (`authYantra`, branch `announcements`)

Backend test command (from `auth-service/`): `../envAuth/Scripts/python.exe -m pytest -q <path>`
Console test command (PowerShell, from `ui/`): `npx vitest run <path>`

### Task 10: Announcement model and validation

**Files:**
- Create: `auth-service/migrations/versions/014_announcements.py`
- Modify: `auth-service/models.py` (`Announcement`)
- Create: `auth-service/services/announcement_service.py`
- Test: `auth-service/tests/test_announcements.py`

**Interfaces:**
- Produces: the `Announcement` columns per spec §6.1, with `delivery_status` default `not_sent` and `app_id` FK to `registered_apps.id`.
- Produces: `validate(fields: dict, app: RegisteredApp) -> dict` (raises `ValueError`).
  - The link host must exactly equal `urlsplit(app.webhook_url).hostname`. For CountPanda that's `countpanda.com`.
  - Confirm the production `webhook_url` host during release. If it differs, the allowed host is a new nullable `RegisteredApp.public_host` column, not the webhook host. Record it as a ruling.
- Produces: `display_delivery(row, now) -> str` returns `"unknown"` when `delivery_status == "sending"` and `updated_at < now - 10 min`; otherwise it returns `delivery_status`.

- [ ] **Step 1: Write failing tests:** `test_validate_limits` (the same cases as CountPanda Task 2, including the exact-host cases), `test_display_delivery_unknown_after_10_minutes`, and `test_only_drafts_editable` (a service-level `edit()` on a published row raises).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement. The migration's `down_revision` is `013` (check the revision id inside `013_sessions_ended_at.py`).**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(announcements): model and validation`.

### Task 11: Delivery with a recorded outcome

**Files:**
- Modify: `auth-service/services/webhook_service.py`
- Modify: `auth-service/services/announcement_service.py` (`deliver`)
- Test: `auth-service/tests/test_announcements.py` (respx, as `test_app_webhooks.py` does)

**Interfaces:**
- `_post_with_retry(url, make_request, attempt=1, accept=None) -> bool`. `accept` is an optional `Callable[[httpx.Response], bool]`; without it, success stays `resp.is_success`. Existing callers ignore the return value, so lifecycle events are unchanged.
- `announcement_service.deliver(announcement_id: UUID, event: str) -> None`:
  1. Set `sending`.
  2. Sign and POST straight to the app's `webhook_url` with the decrypted secret, building the request the same way `_deliver_app` does.
  3. `accept = lambda r: r.status_code == 200 and r.json().get("accepted") == str(id)`, with safe JSON parsing.
  4. Then set `delivered`, or `failed` with `last_delivery_error` (a short label, never message text).
  5. Use a fresh DB session inside the task, started with `background.in_background`.

- [ ] **Step 1: Write failing tests:**
  - `test_delivered_on_accepted_200`.
  - `test_204_counts_as_failed`.
  - `test_wrong_accepted_id_failed`.
  - `test_retries_then_failed`: patch the delays to 0.
  - `test_lifecycle_events_unchanged`: the existing `test_app_webhooks.py` still passes.
  - `test_signature_matches_countpanda_scheme`: the HMAC covers `f"{ts}." + body`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `test_announcements.py` and `test_app_webhooks.py`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(announcements): delivery with recorded outcome`.

### Task 12: Superuser-only routes

**Files:**
- Create: `auth-service/routes/platform_announcements.py` (`APIRouter(prefix="/admin/platform/apps/{app_id}/announcements")`), registered in `main.py`
- Test: `auth-service/tests/test_announcements.py`

**Interfaces:**
- Routes per spec §6.1: list, create, patch, publish, withdraw, resend.
- Each route calls `_require_super(db, authorization)` from `routes/admin.py`.
- Each write route calls `AuditService.log(...)` with the action (`announcement.create|edit|publish|withdraw|resend`) and the announcement id, never the body.
- Publish sets `status='published'`, `published_at`, `published_by`, and defaults `show_from` to now. It then starts `deliver(id, "announcement.published")`.
- Withdraw sets `status='withdrawn'`, `withdrawn_at` and `withdrawn_by`, then starts `deliver(id, "announcement.withdrawn")`.
- Resend sends the event for the current status. A draft gives 409.
- List rows include `display_delivery`.

- [ ] **Step 1: Write failing tests:**
  - `test_org_admin_gets_403_everywhere`: the owner of a CountPanda org, not a superuser, gets 403 from all six routes.
  - `test_plain_user_403`.
  - `test_superuser_full_flow`: create, edit, publish, withdraw; delivery is called twice, with the right events.
  - `test_publish_published_409`.
  - `test_edit_published_409`.
  - `test_resend_draft_409`.
  - `test_audit_written_without_body`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full auth-service suite.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(announcements): superuser routes`.

### Task 13: Console Announcements page

**Files:**
- Create: `ui/src/pages/platform/PlatformAnnouncementsPage.tsx`
- Modify: `ui/src/api/platform.ts` (announcement calls and types)
- Modify: `ui/src/App.tsx` (lazy route `platform/announcements`, wrapped the same way as the other platform routes) and the Platform navigation
- Test: `ui/src/pages/platform/__tests__/PlatformAnnouncementsPage.test.tsx`

**Interfaces:**
- The page picks the CountPanda app from the registered apps list. If there's exactly one app with a webhook, it's preselected.
- The list columns are: kind, title, status, delivery (`not_sent` | `sending` | `delivered` | `failed` | `unknown`, in plain words), show window, and published by.
- The form has kind, title (with a counter out of 80), body (counter out of 500), link URL and label, show from and until. It shows a live preview styled like the CountPanda bell item: icon, title, body, link button.
- Publish and Withdraw confirm first. The publish text includes "goes to all CountPanda users".
- Resend is shown when the delivery is `failed` or `unknown`.

- [ ] **Step 1: Write failing tests:**
  - `hidden for non-superusers`: it uses the existing `PlatformOnly`.
  - `counter blocks 81-char title`.
  - `preview updates as you type`.
  - `publish asks for confirmation with "goes to all CountPanda users"`.
  - `resend shown for failed and unknown only`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full console suite, `npx tsc -b --noEmit`, and `npm run build`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(announcements): console page`.

---

## Release (only on the owner's yes; not part of execution)

1. CountPanda first:
   - back up, migrate to 0043, restart `worthwise-api`;
   - deploy the web bundle;
   - check `/me/inbox/count` answers 401 without a token.
2. authYantra:
   - confirm exactly one CountPanda `RegisteredApp` with `webhook_url` set;
   - back up, run migration 014, deploy auth-service and the console, per the authYantra console deploy notes (build the console against the production API, not localhost).
3. Send a test service notice with a short `show_until`. Check that it shows `delivered` in the console and appears in the bell, then withdraw it.
