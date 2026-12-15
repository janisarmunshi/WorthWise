# Money lent: proof, borrower contacts and repayment reminders

Date: 2026-12-14. Status: approved in conversation; this document records it.

## Intent

WorthWise promises that a family is never left guessing. Money lent to relatives and friends is
where that promise is most often broken: nobody knows who owes what, and a claim cannot be checked.
This change makes each money-lent record carry its **proof**, the **borrower's contact details**,
and **repayment reminders** that the owner either sends themselves in one tap or lets WorthWise send
on a schedule.

## Goals

- Attach proof to a money-lent record: up to 20 PDF, JPEG or PNG files (promissory note, transfer
  receipt, chat screenshot), shown and opened like holding documents.
- Store the borrower's mobile number (with country code) and email, both optional.
- Per loan, a reminder method: **Off**, **I send them** (default for new loans), or **Automatic**.
- **I send them:** "Remind on WhatsApp" and "Remind by email" buttons open the owner's own WhatsApp
  or mail app with a polite, prefilled message; the owner edits and sends.
- **Automatic:** WorthWise emails the borrower on a schedule; WhatsApp joins later (see below).
- The owner's morning digest lists money lent that is due soon or overdue.
- Every reminder (sent automatically or prepared by the owner) is listed on the loan.

## Non-goals

- Collecting money, payment links, or tracking whether a reminder was read.
- Reminders for money the user borrowed: those are the user's own Loans, already in the digest.
- Automatic WhatsApp being live now. It is **built but switched off** until a WhatsApp Business
  account is connected (decided 2026-12-14).

## Anti-goals

- A borrower getting messages after they asked to stop, after the loan is settled, or more often
  than the schedule.
- A borrower getting an automatic WhatsApp message without having agreed to it.
- Borrower contact details or proof reaching anyone who cannot see the loan.
- Anything country-specific hardcoded: phone numbers are international, wording is plain English,
  amounts use the loan's own currency.

## Approaches

1. **Both ways, chosen per loan (chosen).** Owner-sent reminders use WhatsApp click-to-chat links
   (`https://wa.me/<number>?text=…`) and `mailto:` links: free, no setup, sent from the owner's own
   number. Automatic reminders go out from WorthWise's timer.
2. **Owner-sent only.** Simplest, but the owner asked for automatic too. Rejected.
3. **Automatic only.** Messages from an unknown business number feel cold to family, and WhatsApp
   needs Meta setup first. Rejected.

For automatic WhatsApp, the **Meta WhatsApp Cloud API directly** (my call) rather than a reseller
such as Twilio: no middleman fee, and the sender sits behind a small interface so a reseller can be
swapped in later.

## Design

### Data (one migration, `0025_lending_contacts_reminders`)

- `lending` gains:
  - `contact_phone` String(20), nullable: digits with a leading `+` (E.164), validated on save
    (`+` then 8 to 15 digits; spaces, dashes and brackets are stripped first).
  - `contact_email` String(320), nullable, validated like nominee emails.
  - `reminder_mode` String(10), not null, default `'manual'`: `off`, `manual` or `auto`.
    Existing rows get `manual`.
  - `borrower_link_version` Integer, not null, default 0. The borrower's link token is not stored:
    it is `HMAC-SHA256(WW_MASTER_KEY-derived key, "<lending id>:<version>")`, url-safe, so every
    reminder carries the same working link and nothing secret sits in the table. Changing the
    contact email bumps the version, which ends the old links. (My call, replacing a stored hash:
    with only a hash, each email would need a new token that kills the links in earlier emails.)
  - `stopped_at` DateTime(tz), nullable: the borrower asked to stop. No automatic reminder of any
    kind is sent while it is set; the owner sees "the borrower asked to stop reminders". Changing
    the reminder method never clears it. (Final review, migration `0026_lending_stopped_email`:)
    the stop also records `stopped_email`, the contact email it was asked from, and holds only
    while the contact email is that address. Changing the email to another address (or removing
    it) lets reminders go to the new one; changing it back restores the stop, so a stop cannot be
    undone by changing the email away and back. A stop recorded before `stopped_email` existed
    holds until the email changes, and is lifted then. One helper, `is_stopped`, is the rule
    everywhere.
  - `whatsapp_consent_at` DateTime(tz), nullable: the borrower agreed to WhatsApp reminders.
- New `lending_document`, shaped like `holding_document` (household_id, lending_id, name,
  content_type, size, storage key, created_by), stored through `app/services/attachments.py`.
  Cascade on lending delete; files removed when their row is removed.
- New `lending_reminder` (the history on the loan): household_id, lending_id, `channel`
  (`email` | `whatsapp`), `how` (`auto` | `manual`), `stage` (`before` | `due` | `overdue`),
  `overdue_number` (1 to 6, null otherwise), `created_at`, `status` (`sent` | `failed` |
  `prepared`), `error` (String(300), nullable), `for_due_on` (Date: the due date the stage was
  worked out from). Unique `(lending_id, channel, stage, overdue_number, for_due_on)` where
  `how = 'auto'`, so the timer never sends the same stage twice for one due date, and a new due
  date starts a fresh set of stages.
- The new tables follow the household RLS policy and `ww_app` grants like `lending`. The timer
  finds due loans through `ww_system` (read-only; it gets SELECT on `lending`, `lending_entry`,
  `lending_reminder` and `app_user`) and writes history rows and token hashes through a
  household-scoped `ww_app` session, as the nominee timer does.
- Backup and restore carry the new `lending` columns and `lending_reminder` rows;
  `lending_document`, like `holding_document`, is left out (a backup file carries no files), and
  `stopped_at`, `stopped_email` and `whatsapp_consent_at` are restored (a borrower's choice
  survives a restore); `borrower_link_version` is restored too. Links in emails sent before a
  restore do not work afterwards: restore gives every row a new id, and the link carries the
  loan's id, so the old links get the usual 404 and the next automatic email carries a new link.
  Restoring a backup into a second organization while the original one still runs makes both
  send automatic reminders for the same loans, so the borrower gets each one twice; switch the
  loans to manual (or close the original) when moving organizations.

### Who may do what

- Reading contacts, proof, reminder method and history: anyone who can see the loan's project
  (same rule as reading the loan today), including an open nominee of that project.
- Changing contacts, method, adding or removing proof, and preparing owner-sent reminders:
  `transaction.create` on the project, as for every other money-lent change.
- Nominees and other read-only people see the details and documents but no buttons.

### API (`app/api/v1/lendings.py`)

- `POST /lendings` and `PATCH /lendings/{id}` accept `contact_phone`, `contact_email`,
  `reminder_mode`. Choosing `auto` without a due date or without an email is a 422 with a plain
  reason ("automatic reminders need a due date and the borrower's email").
- `LendingRead`/detail gain the three fields plus `stopped` (bool), `whatsapp_agreed` (bool),
  `documents` (like holdings) and `reminders` (history, newest first, last 50).
- Documents: `POST /lendings/{id}/documents`, `GET /lendings/{id}/documents/{doc_id}`,
  `DELETE /lendings/{id}/documents/{doc_id}`, with the holding rules (20 files, size limit from
  `attachment_max_bytes`, PDF/JPEG/PNG, 404 outside the caller's projects).
- `POST /lendings/{id}/reminders/prepared` with `{channel}`: records a `manual`/`prepared` history
  row when the owner taps a remind button (the app cannot know whether they then pressed send),
  at most one per channel per day (a second tap the same day updates nothing). It has no effect on
  the automatic schedule. Returns the message text the button uses, so wording lives in one place
  (backend).
- Public, no sign-in, by token (`/api/v1/borrower/{token}`):
  - `GET`: who lent, what is owed, due date, whether reminders are on, and whether WhatsApp
    reminders are available (switch on) and agreed. Nothing else about the lender's books.
  - `POST …/stop`: sets `stopped_at`. `POST …/whatsapp`: sets `whatsapp_consent_at` (404 while
    automatic WhatsApp is switched off).
  - The token is a 256-bit HMAC (see Data), so guessing is not feasible; there is no rate limiter in
    the app today and none is added. Every bad, old or unknown token gets the same 404. Stopping
    is a POST behind a page button, so link scanners in mail systems cannot stop reminders by
    fetching the URL. The endpoint finds the loan by recomputing the HMAC for the lending id carried
    in the token (`<lending id>.<hmac>`), compared in constant time.
- Frontend page `/borrower?token=…`: a small public page with the facts above and the two buttons.

### Message wording (one module, `app/services/lending_reminders.py`)

- **The amount still owed** is the loan's existing `outstanding` (the receivable balance from its
  entries: principal lent minus principal repaid and written off). Interest is never added; it is
  "a reminder of the terms". A loan always starts with its first lend entry, so a new loan owes
  its amount. Settled = outstanding at or below zero.
- **The lender** named in messages, the `From` display name and `Reply-To` is the person who
  created the loan; if that account is gone, the organization's first owner. Display name falls
  back to the email address. (My call.)

- Owner-sent and automatic messages share one renderer: greeting by the borrower's name as
  recorded, the amount still owed in the loan currency, the due date (or "overdue since"), the
  owner's name, and a closing line. No interest figures unless an interest rate is recorded, then
  one line stating the agreed rate. Plain text only.
- Automatic emails add the borrower link ("stop these reminders", and when WhatsApp is on, "get
  them on WhatsApp instead"), and the line "Sent by WorthWise for <owner name>". They are sent
  with `From: <owner name> via WorthWise <smtp_from>` and `Reply-To: <owner email>`, so replies go
  to the owner. `mailer.send` gains optional `reply_to` and `from_name` arguments.
- Owner-sent: WhatsApp link `https://wa.me/<digits without +>?text=<url-encoded message>`; email
  link `mailto:<email>?subject=…&body=…`. Buttons appear only when the matching contact exists.

### Automatic schedule (timer, `run_lending_reminders` in the 15-minute loop)

- The first automatic email reaches a borrower who has not agreed to anything; it carries the stop
  link, as agreed in conversation (2026-12-14). There is no confirmation step before email.
- Runs for loans with `reminder_mode = 'auto'`, a due date, an amount still owed above zero,
  `stopped_at` null, and an email (or, later, agreed WhatsApp).
- Stages: `before` = 3 days before the due date; `due` = on the due date; `overdue` n = every 7
  days after the due date (due + 7, + 14, …) for n = 1 to 6, then nothing more.
- "Today" is the date in the lender's time zone (the lender as defined under Message wording;
  their saved time zone, else UTC); a stage
  is sent after 09:00 local, once (enforced by the unique key). A stage missed because the server
  was down is sent the next time the timer runs that day; stages from earlier days are skipped, not
  sent in a burst, except the most recent overdue stage.
- Channel per stage: email when an email exists; WhatsApp too when the switch is on and the
  borrower agreed. A send failure records `failed` with a short error and is retried on the next
  run of the same day only.
- Settled loans (owed reaches zero, or written off) stop at once; changing the due date resets
  which stages are still ahead (history rows stay).

### Automatic WhatsApp (built, switched off)

- Settings: `WW_WHATSAPP_ENABLED=false`, `WW_WHATSAPP_TOKEN`, `WW_WHATSAPP_PHONE_NUMBER_ID`,
  `WW_WHATSAPP_TEMPLATE` (an approved template name with parameters: borrower, amount, due date,
  owner). Sender in `app/services/whatsapp.py` posts to the Cloud API messages endpoint with httpx.
- While the switch is off: the API never offers WhatsApp consent, the timer never sends WhatsApp,
  and the loan screen says "Automatic WhatsApp is not available yet; automatic reminders go by
  email".
- Setting it up later is an operator task (Meta business verification, number, template
  approval) done by the owner of WorthWise, outside this code.

### Owner's digest (`app/services/reminders.py`)

- Adds money lent with an amount still owed whose due date falls within the person's reminder
  window, and money lent overdue (listed once a week, on the weekday it fell due), for projects
  they can see: "Money lent to Ravi: 25,000.00 INR due 20 Dec" / "overdue since 1 Dec".

### Screens (`frontend/src/components/MoneyLent.tsx`)

- New loan form and the open loan panel gain: mobile, email, reminder method (three choices with a
  one-line explanation each), proof documents (the holding documents block, reused), the remind
  buttons, and the reminder history.
- Status lines: "Borrower asked to stop reminders on 12 Dec", "Automatic reminders need a due date
  and an email", "Next automatic reminder: 17 Dec".
- Fits a 390 px screen and passes the contrast checks used in the last release.

### Testing

- Backend integration: contact validation; method rules (422s); documents (limits, types, 404
  across projects and for nominees of other projects); the schedule (each stage once, the cap of
  six, stop on settle, stop on borrower stop, time zone and the 09:00 rule, no burst after
  downtime); the borrower page (token hash only, POST to stop, WhatsApp 404 while off); mail
  headers (`Reply-To`, display name); digest lines; backup/restore round trip.
- Frontend unit: message rendering for the links (wa.me digits, encoding), method explanations,
  status lines.
- Browser check on the local copy, desktop and phone width, as owner and as a project nominee.

## Left to the builder

- Exact copy of the explanations and status lines, within the tone of the existing screens.
- Whether the documents block is extracted into a shared component or copied.
- Index choices beyond the unique key above.
