# Notification queue, Part B: money-lent reminders, subscription alerts, sending order — design

Builds on the Part A design (`2026-12-27-notification-queue-design.md`), which is live since
2026-12-28 (DB `0039_notification_queue`). Everything Part A settled still holds unless this document
says otherwise.

## Why

The owner wants every automated message to go through one queue, and wants messages about money to go
first. Today the money-lent reminders still send on their own path, and there is no alert before a
subscription is charged; the only notice is a line in the optional morning email.

## Goals

1. **Money-lent reminders on the queue.** Same stages (3 days before, on the day, weekly while overdue,
   up to 6), same wording, stop link, borrower consent and "Automated message from countpanda.com, sent
   for {lender}" footer. History on the loan screen looks the same as before.
2. **Subscription alerts.** The day before a subscription is charged, at 09:00 in each recipient's own
   time zone, its **creator** and its **assignee** get an alert, by email and by WhatsApp when they have
   switched it on.
3. **"Assigned to" on subscriptions.** A new box on a repeating entry whose "This is a" is Subscription:
   one member, chosen from the members who can see that subscription.
4. **Sending order.** When more is waiting than one round sends, money-lent reminders go first, then
   subscription alerts, then to-do alerts; within a type, oldest first.
5. **Privacy notice** updated in the same release.

## Non-goals

- Alerts for bills, salaries, rent or general repeating entries (only Subscription in this phase).
- Rent and receivable dunning with levels (a later phase).
- A screen listing every message sent.
- Changing the morning email. It keeps listing subscriptions; a person may get both the morning line and
  the alert.
- Switching WhatsApp on. It stays off until a Meta account exists.

## Anti-goals (a failure even if it works)

- A message sent twice (unchanged from Part A: the unique key and claim-before-send stay).
- A subscription alert reaching someone who can't see that subscription, or after they lost access.
- A money-lent stage the old path already sent being sent again after the switch, or the loan's
  reminder history changing.
- An alert carrying the account name or any figure the recipient can't otherwise see.

## Approaches considered (sending order)

- **A. Rank by type, chosen.** Each message type has a fixed rank in code (money-lent 1, subscription 2,
  to-do 3). The sender takes due rows in order of rank, then `send_at`, then `id`. Nothing stored;
  changing the order is a one-line change that also applies to rows already waiting.
- B. A priority number saved on each row. Only useful for ranking one message above others of its own
  type, which nothing needs.
- C. Separate passes per type. Same result as A with three loops to maintain.

## Decided with the owner (2026-12-28)

- **Retries stay as built**: a timeout is retried even though the other side may have accepted it
  (possible duplicate accepted over a lost message). This settles Part A's deferred minor M2.
- Subscription alerts go to **the creator and the assignee**, **the day before the charge**.
- Subscriptions get an **"Assigned to"** box.
- Sending order by **type rank**: money-lent, then subscriptions, then to-dos.

## How it works

### Sending order

- The kind registry (`Kind` in `services/notifications.py`) gains a rank: `lending_reminder` 1,
  `subscription_due` 2, `todo_due` 3. A kind with no rank, or an unknown kind, sorts last.
- `send_due` orders its due query by that rank (a `CASE kind …` built from the registry), then
  `send_at`, then `id`, and still takes at most `BATCH` (500) per round.

### Money-lent reminders on the queue (`lending_reminder`)

As written in the existing plan's Tasks 8 and 9
(`docs/superpowers/plans/2026-12-27-notification-queue.md`), which stay the reference:

- The loan's producer queues rows with `kind=lending_reminder`, keyed by loan, due date, stage, overdue
  number and channel. It reads `notification` rows where it used to read automatic `lending_reminder`
  rows. The daily cap and "one per loan per channel per lender's day" keep working.
- At send time, the message is still wanted only if the loan is not stopped, its reminder mode is
  automatic, its due date is the one in the key, something is still owed, the lender resolves, and the
  channel's contact (and, for WhatsApp, consent and the template) is present. Otherwise it is cancelled.
- Email from "{lender} via CountPanda", reply-to the lender; WhatsApp parameters as today.
- The old money-lent block in the worker, and its own claim and send code, are removed.
- History on the loan screen: the owner's own prepared reminders plus the queue's rows for that loan,
  newest first. A row still `queued` shows "Waiting"; `sending` shows "Not confirmed".
- **Migration copies history.** Existing automatic `lending_reminder` rows are copied into `notification`
  as `sent` or `failed` history, never `queued`. Downgrade copies queue rows made since back, so the old
  code would not send a stage twice. Both tables have forced RLS, so the copy lifts and restores FORCE in
  the same transaction (the `0038` pattern).
- **Backups** keep the money-lent history rows (sent and failed) and never to-do or subscription alerts.

### Subscription alerts (`subscription_due`)

- **What counts.** A repeating entry with `kind = 'subscription'`, `active`, a `next_due`, and not past
  its end (end date or count). Review-draft entries count too: a charge is still expected.
- **When.** 09:00 in the recipient's local time on `next_due − 1`. The rules for an unknown time zone,
  for an alert whose moment passed before the entry existed, and for a date that arrives before it could
  go are the same as for to-do alerts.
- **Who.** The entry's creator and its assignee, each once even if they are the same person. A
  recipient must be an active member of the organisation and must be able to **see the subscription**:
  the existing rule `recurring_visible` (permission to make entries and access to the entry's project).
  A blank creator (older entries, deleted accounts) means only the assignee.
- **Key.** `subscription_due:{entry}:{next_due}:{user}:{channel}`. A changed charge date gives a new
  alert for the new date; the old date's queued row is cancelled at send time.
- **Re-checked at send.** The entry exists, is still an active subscription, its `next_due` is still the
  key's date, the recipient is still its creator or assignee, still an active member, still passes
  `recurring_visible`, their local date is still before the charge date, and the channel is still
  allowed. Otherwise cancelled.
- **Email.** From "CountPanda". Subject `Subscription charged tomorrow: {name}`. Body: Hello, the name,
  the amount and currency (the same figure the Subscriptions screen shows; the line is left out when the
  amount isn't fixed), the charge date, the project, the organisation, a link to the Subscriptions screen,
  then `--`, "Automated message from countpanda.com" and "Change these alerts in your Profile:
  {base}/profile". **No account names** (accounts can be private).
- **WhatsApp.** Template from `whatsapp_templates["subscription_due"]`; parameters: person's name,
  subscription name, amount text (or "not set"), date text, organisation. The template's fixed text ends
  with the CountPanda line.

### "Assigned to" on subscriptions

- New nullable column `recurring_entry.assignee_id`, a reference to `app_user` with `ON DELETE SET
  NULL` (like `created_by`).
- Shown on the Repeat… form (and wherever a repeating entry is edited) only when "This is a" is
  Subscription. The choices are the members who pass `recurring_visible` for the entry's project, plus
  "Nobody". The server rejects anyone else (422).
- Changing "This is a" away from Subscription clears the assignee.
- If the assignee later loses access, the stored value stays, the alert is not sent, and the form shows
  the name with "(no access)" so the owner can change it.
- The Subscriptions screen shows "Assigned to {name}" on each subscription that has one.
- Restore from a backup sets `assignee_id` to empty, as it already does for a to-do's assignee (the
  people it named are not in the new organisation); `created_by` keeps becoming the person restoring.

### Profile

- A **Subscription alerts** section next to To-do alerts, with the same two boxes, "Email me" and
  "WhatsApp me", both on by default. New columns `app_user.subscription_alert_email` and
  `subscription_alert_whatsapp`. The WhatsApp number and agreement stay shared, set once.
- Account deletion: the new columns go with the account; `forget_person` already cancels queued rows of
  every kind.

### Privacy notice (same release, `frontend/src/legal/pages.tsx`)

- The "Notifications sent" bullet now covers to-do alerts, subscription alerts and automatic money-lent
  reminders: what it was about, when, and the address or number it went to, never the message itself,
  kept 13 months.
- The emails you can turn on or off add "subscription alerts the day before a subscription is charged".
- The record of money-lent reminders is described as part of that same 13-month record. The `UPDATED`
  date is set at merge.

## Permissions

- Producers read on the read-only system role; claiming, re-checking and recording run on the app role
  inside each organisation, as in Part A.
- `ww_system` keeps SELECT only on `notification`. It needs SELECT on the new `recurring_entry` and
  `app_user` columns, which its table-level grants already give; the rehearsal checks it.

## Testing (for the builder)

- Sending order: with more due rows than one batch, money-lent rows are taken before subscription rows,
  and those before to-do rows. An unknown kind goes last.
- Money-lent: every existing schedule and contact test still passes on the queue. A stage is sent once
  across two runs at the same time. A stage the old path already sent is not sent again after the
  migration.
- Subscriptions: creator and assignee each get one alert, and one if they are the same person. A member
  without project access, or without permission to make entries, gets none. Someone who loses access
  after queuing is cancelled. A changed charge date cancels the old alert and queues the new one. An
  inactive or ended entry, or a kind changed away from Subscription, gets none. A switched-off channel is
  cancelled. The amount line is missing when the amount isn't fixed. The email never contains an account
  name.
- Assigned to: the server accepts only members who can see the subscription; it is cleared when the
  kind changes; it is emptied on restore.
- Migration: up/down/up with seeded money-lent history; the history count matches before and after; no
  `queued` rows are created.

## Settled after the builder check (from the code, 2026-12-28)

1. **The charge date doesn't move early.** The repeating-entry worker posts an entry only once
   `next_due <= today` and only then advances `next_due`, so on `next_due − 1` the date is still the
   one in the key. `next_due` is a plain calendar date; "the day before" is worked out in each
   recipient's zone, as for to-dos. If the worker is behind and the charge date has arrived, the alert
   is cancelled by the "local date still before the charge date" check, never sent late.
2. **Ended entries.** When an entry passes its end date or count, the worker sets `next_due` to empty
   (`services/recurring.py`), so "active and has a `next_due`" is the whole test.
3. **Member checks.** As in `todo_alerts`: the recipient must have an active `household_member` row
   (checked explicitly, at queue and at send), and `recurring_visible` is evaluated on
   `member_context(session, user, member)`, which reflects their current role and project access. The
   assignee picker uses one shared helper that lists eligible members for a project.
4. **Amounts.** A repeating entry can't hold a hidden split; everyone who passes `recurring_visible`
   already sees its amounts in full (`api/v1/recurring.py` `_read`). No extra amount check is needed,
   because creator and assignee must both pass that same rule.
5. **Money-lent cutover.** The worker runs inside the API process; a deploy stops the API before the
   migration and starts it after, so old and new code never run together. Old rows carry the due date
   they were for, and the queue key does too, so a re-dated loan behaves exactly as before (its new date
   starts its own stages).
6. **Columns.** `for_date`, `stage` and `stage_number` already exist on `notification` (added in 0039).
7. **Restore.** See "Assigned to" above: emptied on restore, like a to-do's assignee.
8. **Rank in the query.** A `CASE` over the registered kinds in `ORDER BY` is fine at this size; the due
   index still filters `status = 'queued'`.

## Left to the builder

- Whether the lending history copy and the new columns share one migration or two (`0040`, `0041`).
- Where the assignee picker sits on the form, and the exact wording of "(no access)".
- How `recurring_visible` is evaluated for a member at send time (Part A uses `member_context` for
  `todo_access`; the same approach is expected).
- Python helper for the subscription amount, matching the Subscriptions screen's `fixedAmount`.
