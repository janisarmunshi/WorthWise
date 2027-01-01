# Notification centre (bell) — design

Date: 2027-01-01. Status: draft for the owner's approval. Repos: CountPanda (`wothWise`) and
authYantra (`authYantra`: auth-service and the console in `ui/`).

## 1. Intent

CountPanda can only reach people by email today. The owner wants a bell icon in the app, with an
in-app list of messages for each person. It carries three kinds of message:

- **Personal alerts**: the alerts CountPanda already sends by email (to-do due, card due), and
  later the Zakat reminders.
- **Service notices**: planned downtime, changes to the service.
- **Promotional messages**: offers and news from CountPanda.

General messages are written and sent by a platform administrator from a new page in the
authYantra console (the owner's choice, over a server command or an admin page inside CountPanda).

This is the first of two projects. Zakat Manager comes next and uses the bell for its in-app
reminders. Nothing here is Zakat-specific.

## 2. Goals

- A bell in the CountPanda header with an unread count and a panel listing the person's messages.
- Each message belongs to one person. No other household member, nominee or support session can
  see it.
- Existing personal alerts can also arrive in the bell. The person chooses email, in-app or both,
  per alert type.
- A platform superuser can write, preview, publish, withdraw and resend a service notice or
  promotional message for all CountPanda users from the authYantra console.
- People can switch off promotional messages. Service notices can't be switched off.
- People can set their time zone in Preferences, so that "9 am" alerts arrive at 9 am local time.

## 3. Non-goals (this release)

- Browser or phone push notifications, sounds, or WhatsApp copies of in-app messages.
- Email copies of service notices or promotional messages.
- Targeting a subset of users (by country, plan, language). Every message goes to all CountPanda
  users.
- Hindi or other translations of console-written messages. Messages are written in one language.
- Rich text, images or attachments in messages. Plain text plus one optional link.
- A site-wide banner outside the bell.
- Zakat reminders themselves (next project).

## 4. Anti-goals (a failure even if it works)

- **A household owner can broadcast.** Every CountPanda household is an authYantra organisation,
  so "org admin" in authYantra means any household owner. Only *platform superusers*
  (`AuthService.is_super_user`) may write or send messages. An org-admin check is not enough.
- **authYantra learns who read what.** Read state stays in CountPanda. authYantra knows only what
  it sent and whether CountPanda accepted it.
- **A message leaks across people.** A household member sees another member's alert, or an alert
  shows an amount the reader may not see (hidden amounts).
- **Promotions that can't be switched off**, or promotions that light up the unread badge.
- **A link that takes people off-site** to a lookalike page, if a console account is compromised.
- **The bell nags.** The count only includes things that need attention.

## 5. Approaches considered

### How a console message reaches CountPanda

1. **Push over the existing signed webhook (chosen).** authYantra already POSTs signed lifecycle
   events to CountPanda (`POST /webhooks/authyantra`, HMAC-SHA256 over `"{ts}." + body`, 300-second
   replay guard, secret per registered app). Two new events carry the message. It reuses a
   channel that's already tested and in production. Its weakness: authYantra retries happen in
   memory (5 s, 30 s, 120 s) and are lost if the service restarts, so the console must show
   whether delivery succeeded and offer Resend.
2. **CountPanda pulls from an authYantra API on a timer.** This needs a new service credential and
   a new read API, and introduces delay. It gains nothing over push with a Resend button.
3. **The console writes into CountPanda's database.** This couples two systems at the database
   level. Rejected.

### How messages are stored in CountPanda

1. **A general message is stored once; each person has their own read record (chosen).** Publish
   is one row. People who never log in cost nothing. Withdraw is one update.
2. **One copy per user when published.** This is slow to publish, creates rows for dormant
   accounts, and makes withdrawal touch every row. Rejected.

### How personal alerts appear in the bell

1. **A new `inapp` channel in the existing notification queue, with text made when the message is
   read (chosen).** This reuses the queue's dedupe keys, send time, per-kind settings and purge.
   The queue already keeps no message text. The in-app text is made from the subject when the
   panel is read, under the reader's own access rules. So a hidden amount stays hidden, and an
   alert about a deleted or no-longer-visible to-do disappears.
2. **A separate inbox table with the text stored.** This breaks the "no message text kept" rule,
   and stored text can go stale or reveal amounts the reader later loses access to. Rejected.

## 6. Design

### 6.1 authYantra: announcements

**Table `announcement`** (auth-service, new migration):

| column | notes |
|---|---|
| `id` | UUID, primary key, also the id CountPanda stores |
| `app_id` | the registered app it's for (CountPanda); FK to `registered_apps` |
| `kind` | `service` or `promo` |
| `title` | required, at most 80 characters, plain text |
| `body` | required, at most 500 characters, plain text (line breaks kept) |
| `link_url` | optional; must be `https://` and on the app's own host (for CountPanda, `countpanda.com`) |
| `link_label` | optional, at most 30 characters; needed when `link_url` is set |
| `show_from` | when it starts showing (default: when published) |
| `show_until` | optional; after this it's hidden (for example, the end of a downtime) |
| `status` | `draft`, `published`, `withdrawn` |
| `delivery_status` | `not_sent`, `sending`, `delivered`, `failed` (for the latest send) |
| `last_delivery_error` | short label, never the message |
| `created_by`, `published_by`, `withdrawn_by` | user ids |
| `created_at`, `published_at`, `withdrawn_at`, `updated_at` | timestamps |

Rules:

- Only drafts can be edited. To change a published message, withdraw it and publish a new one.
  That way, what a person read is the text they saw.
- `show_until`, when set, must be after `show_from`.
- The console rejects a link that isn't `https://` and on the app's host. The server also checks
  this, and CountPanda checks it again when receiving.

**Routes** (auth-service). There is no `/admin/platform` prefix today, so this release creates one
in a new router file. Every route requires a platform superuser and writes an audit entry through
`audit_service`:

- `GET /admin/platform/apps/{app_id}/announcements`: list, newest first.
- `POST .../announcements`: create a draft.
- `PATCH .../announcements/{id}`: edit a draft.
- `POST .../announcements/{id}/publish`: mark it published and send `announcement.published`.
- `POST .../announcements/{id}/withdraw`: mark it withdrawn and send `announcement.withdrawn`.
- `POST .../announcements/{id}/resend`: send the current state's event again (published or
  withdrawn).

**Delivery.** An announcement belongs to an app, not an organisation. So it doesn't go through
`fire_app_event` / `resolve_app_targets(org_id)`, which fan out per organisation. Instead:

- One signed POST goes straight to the `RegisteredApp` row's `webhook_url`, using the same
  signature and headers as `_deliver_app` and the same 5/30/120 s retries.
- `_post_with_retry` returns nothing and keeps no result today. It is extended (or wrapped) to
  return success or failure.
- A background task records the outcome on the row:
  1. `sending` when it starts.
  2. `delivered` when CountPanda answers **200 with `{"accepted": "<id>"}`**.
  3. `failed` with the error label otherwise. A 204 counts as a failure: it means CountPanda
     didn't understand the event, for example before its own deploy.
- A row left in `sending` for more than 10 minutes (the service restarted mid-retry) shows in the
  console as "Delivery unknown", with Resend.
- `delivery_status` values: `not_sent`, `sending`, `delivered`, `failed`.

- `announcement.published`: `data = {id, kind, title, body, link_url, link_label, show_from,
  show_until, published_at}`.
- `announcement.withdrawn`: `data = {id, withdrawn_at}`.

**Console page.** A new "Announcements" page under Platform, visible only to platform superusers:

- The list shows kind, title, status, delivery status, show window and who published it.
- The form shows a live preview of how the message will look in the CountPanda bell.
- Publish and Withdraw each ask for confirmation first, with "goes to all CountPanda users"
  spelled out.
- A failed delivery shows a Resend button.

### 6.2 CountPanda: receiving announcements

**Webhook.** `app/api/webhooks.py` handles the two new events, after the existing signature
checks:

- `announcement.published`: validate the fields (kind, lengths, link on `countpanda.com` over
  https, valid dates). Then upsert by `id`. A repeat delivery changes nothing beyond the
  overwrite.
- `announcement.withdrawn`: set `withdrawn_at`. If the announcement is unknown, store a withdrawn
  placeholder, so a late "published" arriving after it can't resurrect it.
- Both are idempotent; delivery is at least once. Both answer **200 `{"accepted": "<id>"}`** once
  stored, which is how authYantra knows delivery worked. A validation failure answers 400 and
  stores nothing.

**Table `announcement`** (CountPanda, new migration): the fields above plus `received_at` and
`withdrawn_at`. This table is global, not household-scoped, so it's outside the household RLS
policies. `ww_app` can read it. Writes go through whichever path the builder picks to match how
`token_revocation` (also without RLS) is written today.

**Table `announcement_read`:** `(user_id, announcement_id)` primary key, `read_at`. `user_id` is
the `app_user` id, which is per person across households. Like `announcement`, this table has no
household RLS. Every query filters on the signed-in person's `app_user` id in app code, and only
the `/me/inbox*` routes touch it.

### 6.3 CountPanda: personal alerts in the bell

- Add `inapp` to the queue's channels: `CHANNELS` and the `channel_known` check constraint, in a
  new migration.
- Add `read_at` (nullable) to `notification`, used only by `inapp` rows. Alert rows are read on the
  normal household RLS session for the token's current household, as every other household route
  does.
- An `inapp` row is queued at the same moment, and with the same `send_at` (9 am local on the alert
  day), as the email row for the same alert. So the bell and the email agree. The dedupe key
  includes the channel, so each channel has its own key.
- Each `Kind` can add an optional `render_inapp(session, row, reader) -> InAppItem | None`. Kinds
  without it never queue `inapp` rows. This release gives it to the to-do alert and the card-due
  (subscription) alert. Debt reminders go to borrowers outside the app, so they don't get it.
- The worker treats an `inapp` row like any other: at `send_at` it's claimed and marked `sent`
  with no outside call. Only `sent` rows show in the bell. A cancelled row (its subject went away
  before the send time) never shows.
- `render_inapp` runs when the panel is read, in the reader's own session, with their access and
  hidden-amount rules. It returns `None` (the item is left out) if the subject is gone, no longer
  visible to them, or already dealt with (the to-do is done, the card bill is paid).
- **Ageing:** an in-app alert stops showing, and stops counting, 30 days after its `send_at`, read
  or not. Announcements age out through `show_until`; one without a `show_until` stops showing 90
  days after `show_from`.
- **Per-kind channel choice.** The existing per-person alert settings (`/me/notifications`,
  `channels_for(user)`) gain an in-app switch per alert type next to email. These are new boolean
  columns on `app_user` beside the existing email flags (`todo_alert_inapp`,
  `subscription_alert_inapp`), with server default true. So existing users have in-app on, and
  email is unchanged from today. No bell entries are created for alerts queued before the release.
- Purging follows the queue's existing purge rule. Read and unread in-app rows go at the same age
  as other finished rows.

### 6.4 CountPanda: the inbox API

Every route is for the signed-in person only. Each one refuses a nominee session and a support
("acting as") session with 403, the same way "Only me" to-do folders are protected.

- `GET /me/inbox?before=<cursor>&limit=30` returns the newest 30 items, merged from:
  - announcements that are published, not withdrawn, with `show_from <= now` and (`show_until`
    empty or `> now`). Promotions are left out if the person switched them off;
  - the person's `sent` in-app alerts in the **current household**. A person in two households
    sees each household's alerts only while in that household. Announcements show everywhere.

  Each item has: `id`, `source` (`alert` or `announcement`), `kind` (`service`, `promo`, or the
  alert kind), `title`, `body`, `link_url`, `link_label`, `at`, `read`.
- `GET /me/inbox/count` returns `{unread}`, counting unread personal alerts plus unread service
  notices. Promotions never count.
- `POST /me/inbox/read` takes `{items: [{source, id}]}` or `{all: true}` and marks them read.

### 6.5 CountPanda: Preferences

On `app_user`:

- `promo_off_at` (nullable timestamp): when set, promotions are hidden. Switched in Preferences,
  and from a "Don't show offers" link on any promotional item.
- `time_zone` already exists and `local_now` already honours it. There is no screen for it today.
  Preferences gets a time zone picker (IANA names, validated against `zoneinfo`). When it's empty,
  the app saves the browser's zone (`Intl.DateTimeFormat().resolvedOptions().timeZone`) once on
  sign-in and shows it in Preferences, where the person can change it. This is deliberate: it
  moves existing users' email alerts from 9 am UTC (14:30 in India) to 9 am local time, as
  intended. The Preferences page says so next to the picker.

### 6.6 CountPanda: the bell

- **Header.** The bell sits on the right, next to the profile menu, on every signed-in screen. The
  badge shows `unread` from `/me/inbox/count`, capped at "99+", and is hidden at zero.
- **Refreshing.** The count loads on sign-in, every 5 minutes while the tab is visible, and when the
  tab becomes visible again. No websockets.
- **Panel.** Clicking the bell opens a panel (full screen on phones):
  - Active service notices are pinned at the top. The rest follow, newest first.
  - Each item shows an icon for its kind (alert, service, offer), the title, the body, the time
    ("2 h ago"), and the link button if it has one.
  - Opening the panel doesn't mark items read. Clicking an item, or "Mark all read", does.
  - Alert items link to their screen (the to-do, the card).
  - An empty panel says "Nothing new. Alerts and notices from CountPanda will show here."
  - "Load more" fetches older items.
- The look follows the existing passbook style, in light mode and violet dark mode. Keyboard: the
  bell is a button with `aria-label` "Notifications, N unread", the panel traps focus, and Esc
  closes it.

### 6.7 Privacy, backup, account deletion

- **Privacy notice** (`frontend/src/legal/pages.tsx`), in the same release: in-app messages and
  read status are kept per person; the time zone is kept; promotional messages can be switched
  off; authYantra sends general messages but never sees who read them. Bump `LEGAL_UPDATED`.
- **Household backup:** `announcement_read` and in-app rows are per person, so they're left out
  of the household backup, like "Only me" rows.
- **Account deletion:** `forget_person` also deletes the person's `announcement_read` rows. Their
  queued in-app rows are cancelled with the rest.
- **Honesty rule:** the features board gets the in-app notification centre moved from Planned to
  Built in the same release.

### 6.8 Tests that matter most

- A household owner (org admin, not a superuser) gets 403 from every announcement route.
- A webhook with a bad signature, or a link off `countpanda.com`, stores nothing.
- A withdrawal before its publish arrives stays withdrawn.
- Member A never sees member B's alerts. A nominee or support session gets 403 from `/me/inbox*`.
- An alert about an amount the reader can't see doesn't show the amount. An alert about a deleted
  to-do disappears.
- Promotions are hidden when switched off and never counted in the badge.
- A notice outside its show window is hidden.
- A 9 am alert for someone in Asia/Kolkata is sent at 03:30 UTC.

## 7. Release

- Two deploys, in this order:
  1. CountPanda first, which accepts the new events and ignores them harmlessly until any arrive.
  2. Then authYantra (auth-service and console).
- Both follow the usual backup-first recipe. Each repo gets its own branch and its own merge when
  the owner says so.
- Before the authYantra deploy, confirm there is exactly one CountPanda `RegisteredApp` row in
  production and that its `webhook_url` is set. Lifecycle webhooks already reach CountPanda, so it
  should be.

## 8. Left to the builder

- The exact migration numbers, and how the no-RLS `announcement` table is granted and written
  (following `token_revocation`).
- The names and shape of `InAppItem`, and the cursor format for `/me/inbox`.
- Where the Announcements page sits in the console's navigation, and its layout, within the
  console's existing style.
- The wording of each in-app alert (short, neutral, with the same facts the email shows).
- Icons.
