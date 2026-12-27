# Notification queue, and to-do alerts the day before — design

Status: draft for the owner's review (2026-12-27).

## Why

CountPanda sends messages from separate pieces of code: the morning email (`services/reminders.py`) and
money-lent reminders (`services/lending_reminders.py`), each with its own schedule, history and
"never twice" rule. The owner wants new notifications — to-do alerts now, rent and receivable reminders
with levels next — to reuse one service instead of copying that logic again.

## Goals

1. One **notification queue**: a feature says "tell this person this, by email or WhatsApp, at this
   time"; one sender delivers it, records what happened, and never sends the same thing twice.
2. **To-do alerts**: the day before a to-do's target date, its creator and its assignee are told by
   email and WhatsApp.
3. **WhatsApp opt-in for members**: each person adds their WhatsApp number in Profile and agrees to
   notifications there; nobody gets WhatsApp without it.
4. **Money-lent reminders move onto the queue** (same stages, wording, stop link and history as today).

## Non-goals

- Rent and receivable reminders with levels (phase 2, on this queue; separate design).
- Moving the morning email onto the queue. It is one combined email per person per day and keeps its
  own job; to-dos stay in it as today.
- In-app notifications, push notifications, SMS.
- A screen listing every message sent (the queue makes this possible later).

## Anti-goals (a failure even if it works)

- A message to anyone who did not agree to WhatsApp, or to an owner who neither created nor was
  assigned the to-do.
- The same alert sent twice (two timer runs, a retry, two servers).
- An alert for a to-do that was done, deleted, re-dated or re-assigned since it was queued.
- Message text or contact details handed to an outside notification company.
- An automated message that does not say it came from CountPanda.

## Approaches considered

- **A. Notification queue with one sender (chosen by the owner).** One table of messages to send;
  features only decide what and when; the sender applies the shared rules.
- **B. Shared send helpers, each feature keeps its own schedule.** Quicker, but every feature repeats
  scheduling, history and de-duplication — the pattern the owner wants to end.
- **C. Outside notification service or extra queue server.** Sends people's names, emails and phone
  numbers to another company, or adds a server to run on one VPS. Rejected.

## Decided with the owner

- To-do alerts go to the **person who created the to-do and its assignee**; not to owners (unless they
  are one of those). The same person once.
- **Both channels**: email and WhatsApp.
- **When**: the day before the target date (N − 1).
- Every automated message says it came from CountPanda: email ends
  "Automated message from countpanda.com"; the WhatsApp template text ends the same way.
- Built as a queue (approach A).

## Proposed (owner can change)

- **Send time**: 09:00 in the recipient's own time zone (`app_user.time_zone`, else UTC), the hour
  money-lent reminders already use. If that moment has passed but the target date has not arrived (a
  to-do created or re-dated late), the alert goes at the next timer run. A to-do created on or after its
  target date gets no alert.
- **"This month" to-dos** (`due_is_month`): told on the last day of the month before.
- **No assignee**: the creator only.
- **Turning alerts off**: Profile gets "To-do alerts" with an email switch (on by default) and a
  WhatsApp switch (on once the person has opted in). Each email ends with a link to Profile to change it.
- **WhatsApp opt-in**: Profile asks for a WhatsApp number (prefilled from the sign-in phone if there is
  one) and a tick "Send me notifications on WhatsApp", stored with the time it was given. Removing the
  number or the tick stops WhatsApp at once.
- **WhatsApp off** (no Meta account yet): WhatsApp messages are not queued at all; email still goes.
  When WhatsApp is switched on, only alerts due from then on are sent by WhatsApp.

## How it works

### The queue

New table `notification` (household-scoped, forced row-level security like every tenant table):

| column | meaning |
|---|---|
| `id`, `household_id` | as everywhere |
| `kind` | `todo_due`, `lending_reminder` (later `dunning`) |
| `subject_id` | the to-do or loan it is about |
| `channel` | `email` or `whatsapp` |
| `user_id` | the member it goes to, when it is a member |
| `to_address` | the email or WhatsApp number used, filled when sent (borrowers have no user) |
| `dedupe_key` | unique; e.g. `todo_due:{todo}:{due_on}:{user}:{channel}` |
| `send_at` | when it may go |
| `status` | `queued`, `sending`, `sent`, `failed`, `cancelled` |
| `attempts`, `last_error` (≤300 chars, never message text), `sent_at`, `created_at` |

- **No message text is stored.** The sender renders the message from the to-do or loan at send time,
  so it always reflects the current title, amount and people, and nothing extra is kept.
- **Never twice**: `dedupe_key` is unique; queuing the same key again does nothing. The key carries the
  target date, so a re-dated to-do gets a new alert for its new date.
- **Producers** (one per feature) run on the existing 15-minute timer and queue what is due now or
  soon. They do not send.
- **The sender** runs after them on the same timer: it reads due `queued` rows across organisations on
  the read-only system role, then for each row, on the app role inside that organisation, locks the row
  and its subject, checks it is **still wanted** (see below), sends, and records `sent` or the error.
  This is how money-lent reminders already claim and send.
- **Retries**: a failed send is tried again at the next two timer runs (3 attempts), then left
  `failed`. Mail and WhatsApp errors are recorded without message text.
- **Still wanted** checks at send time, per kind. For `todo_due`: the to-do exists, is not done, its
  date is still the one in the key, and the recipient is still its creator or assignee and can still
  see it (`todo_access`). For WhatsApp: the person still has a number and the opt-in. Otherwise the
  row becomes `cancelled`.
- **Footers and senders**: email goes through `services/mailer.py`, WhatsApp through
  `services/whatsapp.py` with one approved Meta template per kind (settings become a map
  `whatsapp_templates: {kind: template_name}`; the single `whatsapp_template` stays for the loan
  reminder until renamed).
- **Retention**: `sent`, `failed` and `cancelled` rows older than 13 months are deleted by the nightly
  job.

### To-do alerts (`todo_due`)

- Producer: to-dos not done, with a target date, whose alert moment (above) is due, in organisations
  the timer serves; one row per recipient per channel the recipient has switched on.
- Email subject "To-do due tomorrow: {title}"; body: title, target date, folder/project name, a link to
  the to-do, then "Automated message from countpanda.com" and the Profile link.
- WhatsApp template parameters: name, title, target date, organisation name. The template's fixed text
  ends with the CountPanda line.

### Money-lent reminders on the queue

- Same stages (3 days before, on the day, weekly overdue up to 6), wording, stop link, borrower
  consent and the "Automated message from countpanda.com, sent for {lender}" footer.
- The loan's producer queues rows with `kind=lending_reminder` and keys
  `lending:{loan}:{stage}:{n}:{channel}`; still-wanted re-checks stop requests and the reminder mode as
  today.
- `lending_reminder` keeps the owner's own "prepared" rows; the loan's history shows those plus its
  `notification` rows. Existing automatic `lending_reminder` rows are copied into `notification` by the
  migration so history is unchanged.

### Profile

- WhatsApp number (E.164, checked) and the opt-in tick; the to-do alert switches.
- New `app_user` fields: `whatsapp_number`, `whatsapp_opt_in_at`; new per-person settings
  `todo_alert_email` (default true), `todo_alert_whatsapp` (default true, effective only with opt-in).
  These are a person's own settings across organisations.

### Privacy notice (same release)

- What we keep: your WhatsApp number and when you agreed to WhatsApp notifications; a record of each
  notification sent (what it was about, when, to which address), kept 13 months.
- Who sees it: when WhatsApp notifications are on, Meta (WhatsApp) delivers them and receives the
  number and the message.

## Permissions

- Members manage only their own WhatsApp number, opt-in and alert switches.
- Support (read-only admin access) cannot change them.
- The system role gets SELECT on `notification` (to find due rows); writes happen on the app role.

## Testing (for the builder)

- Never twice: two timer runs, and a retry racing a run, send once.
- Re-dated, done, deleted, re-assigned to-dos are cancelled, and a re-dated one is alerted for the new date.
- Creator = assignee gets one message per channel; no assignee → creator only; an owner who is neither
  gets nothing.
- WhatsApp only with number + opt-in + WhatsApp configured; removing the opt-in cancels queued ones.
- Time zones: 09:00 local; a late-created to-do goes at the next run; none on or after the date.
- Money-lent reminders: the existing suite passes unchanged against the queue.
- No message text in `notification` rows or logs.

## Settled after the builder check (designer's calls, owner can change)

1. **Organisation.** A to-do belongs to one organisation; its alert rows carry that organisation and
   name it in the message. A person in two organisations gets each to-do once (key per to-do).
2. **Who may still be told.** Creator and assignee are both re-checked with the same `todo_access`
   rules at send time: someone who can no longer see the to-do (lost the project, an "Only me" folder
   that is not theirs, removed or suspended from the organisation) is not told — the row is cancelled.
3. **Month to-dos.** The key carries the stored date and the month flag
   (`todo_due:{todo}:{due_on}:{m|d}:{user}:{channel}`), so switching between a day and a month is a new
   alert. The "last day of the month before" is in the recipient's time zone.
4. **Re-assigned.** The old assignee's queued row is cancelled; the new assignee is queued by the next
   producer run and, if the alert moment has passed and the date has not, told at that run.
5. **Recipients re-checked at send.** Rows are queued per recipient, and everything is re-checked when
   sending: switching an alert off (email or WhatsApp) cancels; the email or number used is the
   person's current one, recorded in `to_address` when sent; no email address → cancelled.
6. **Money-lent history migration.** Old `lending_reminder` rows already hold channel, stage,
   overdue number and status, so each maps to exactly one key. The migration copies automatic rows only
   (`how = auto`), skips any key already present, and never queues anything: copied rows are `sent` or
   `failed` history. The rehearsal on a copy of production compares the history before and after.
7. **At most once.** The sender takes rows with `SELECT … FOR UPDATE SKIP LOCKED`, marks the row
   `sending` and commits **before** calling the mail server or WhatsApp, then records `sent` or the
   error. A crash in between leaves `sending`; such rows are never retried automatically (they show as
   "not confirmed") — never twice wins over always delivered.
8. **Retries.** Only errors that can pass (network, timeout, mail server busy, WhatsApp 5xx/429) are
   retried, up to 3 attempts at later timer runs. Permanent errors (invalid number, template refused,
   4xx) fail at once; the opt-in is kept and the person can fix their number. A row whose target date
   has arrived before it could go is cancelled.
9. **WhatsApp switched on later.** Nothing is queued for WhatsApp while it is off; producers only queue
   alerts whose moment is now, so switching on needs no stored time.
10. **Email link.** The footer links to Profile on countpanda.com (sign-in needed); no one-click
    unsubscribe token in this phase.
11. **Time zones.** An unknown or missing time zone counts as UTC; all "day before" and "month before"
    dates are in the recipient's zone.

`status` therefore has one more value: `sending`.

## Left to the builder

- Exact table indexes, the producer look-ahead window, how the sender batches rows, and file layout
  (suggested `services/notifications.py` with a small per-kind registry: producer, still-wanted check,
  renderers).
