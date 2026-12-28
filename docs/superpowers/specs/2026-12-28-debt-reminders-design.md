# Reminders to people who owe you (rent, customers, loans): design

Date: 2026-12-28. Status: owner answered the open questions; awaiting approval.

## Why

Someone has owed the owner for a long time and is not paying. The owner wants CountPanda to chase people who
owe them — tenants, customers and borrowers — with polite reminders that get firmer stage by stage, without
the owner having to send each one. Every message says it was sent automatically from CountPanda, for two
reasons the owner gave: the owner can say "it's the app, not me", which protects the personal relationship,
and every message is word of mouth for CountPanda.

## What the owner decided

- **Every kind of debtor, one system.** Rent and customer accounts (receivable accounts) and money lent all
  use the same reminders. Loans move onto it; their current stages and sender go away.
- **One setup per account.** Each receivable account (a loan's own receivable account included) can carry one
  reminder setup: who the person is, how to reach them, and the account's switch and controls.
- **Nothing is ever sent unless the owner switches it on for that account.**
- **Levels climb on their own, and the owner can hold or raise them.** The level comes from how late the
  oldest unpaid charge is; the owner can hold an account at its level, raise it now, or pause it to a date.
- **Configurable: timing, and the owner's own wording for email.** Each level's timing and email wording are
  set per organisation. WhatsApp uses fixed wording, because WhatsApp only sends text Meta approved in advance.
- **Every automated message says it came from CountPanda** ("Automated message from countpanda.com, sent for
  {name}" — the footer already live for loan reminders) and carries a link the person can use to stop them.
  The owner's own wording can never remove either.
- **Built as approach A** (below).

## Goals

1. A tenant, customer or borrower who is late gets reminders by email (and by WhatsApp once CountPanda has
   a Meta account and the person agreed), firmer as they get later, until they pay or stop them.
2. The owner controls each account: on/off, hold, raise, pause until a date.
3. The owner writes the email wording for each level in their own voice.
4. Loans keep working through the change: no loan reminder that already went out goes again, and stop links
   already sent keep working.

## Non-goals

- Bills or invoices as records of their own (approach C). Lateness is worked out from the ledger.
- The owner's own wording on WhatsApp.
- A "prepare a reminder I send myself" button for rent and customer accounts (loans keep theirs).
- Text messages (SMS), letters, or any channel other than email and WhatsApp.
- Late fees or interest charged automatically.

## Anti-goals (would be a failure even if it works)

- A message to someone who never had reminders switched on, who stopped them, or who has paid.
- A message without the CountPanda line or the stop link.
- A message that shows the debtor anything but their own debt — another account, another person, a project
  name, a note, a hidden split.
- A reminder sent twice for the same step, or a loan reminder sent again after the change.
- Reminders that climb faster than the owner set, or climb while the account is held or paused.

## Approaches considered

- **A. One reminder setup per account, on the notification queue (chosen).** A new setup record on any
  receivable account and one settings record per organisation; lateness is worked out at send time from the
  account's charges and payments, oldest charge first. Loans' contact details, WhatsApp agreement and stops
  move onto their account's setup and the loan-reminder sender is retired. One system; the cost is a careful
  move of loan data.
- **B. Rent and customer reminders next to loan reminders.** Shared level settings, separate contacts and
  code. Quicker and leaves loans alone, but two systems that behave slightly differently — the owner said no.
- **C. Bills as records.** Each charge a record with its own due date, payments matched to them. Most exact,
  but a big new part of the books, and every existing receivable would need its bills entered first.

## How it works

### Who can be reminded

A reminder setup can be added to any active account under Receivables (code 1300 and below) — the account of
a tenant, a customer, or a loan. A loan's setup sits on the loan's own receivable account.

The setup holds:
- **Name** the messages greet ("Hello Kofi").
- **Email**, and optionally a **WhatsApp number** with the person's agreement (as loans have today).
- **Switch**: on or off. Off means nothing is ever sent.
- **Payment term**: due N days after each charge (rent posted on the 1st with N = 5 is due by the 6th).
  Loans don't use it: a loan is due on its due date.
- **Hold**: when on, the level never climbs above where it is now.
- **Raised level**: the owner can set a level now; the level used is the higher of this and the climbed one.
- **Pause until**: no messages before that date.
- **Stops**: addresses and numbers that asked to stop (kept for good, as loans do), and the stop-link version.
- **Who it's sent for**: the person who switched it on, while they are an active member; otherwise the
  organisation's first active owner (today's loan rule).

### How late is it

- **Charges** are what increases the account's balance (debits to the receivable, and its opening balance);
  **payments** are what decreases it. Payments clear the oldest charges first.
- The **oldest unpaid charge** sets the account's lateness: its due date is the charge date plus the payment
  term. For a loan, the due date is the loan's due date and the amount owed is what the loan says is owed
  (today's `owed_for`, interest included).
- The amount in messages is the **whole amount owed** on the account, in the account's currency. Hidden
  splits on the ledger are counted in full in the sum and never itemised.
- Owed zero or less: nothing is sent, and the level starts over at the next charge.

### Levels (per organisation; these are the defaults)

| Level | Name | Starts | Repeats | At most |
|---|---|---|---|---|
| 0 | Heads-up | 3 days before due, and on the due day | — | 2 |
| 1 | Friendly | 1 day late | every 7 days | — |
| 2 | Firmer | 15 days late | every 5 days | — |
| 3 | Final | 30 days late | every 3 days | 4 |

- The organisation can change each level's start, repeat and limit, and switch the heads-up off.
- The level used = the climbed level, held if hold is on, raised to the owner's raised level if higher.
- A repeat counts from the last reminder actually sent for this account, whatever its level.
- When level 3 reaches its limit, reminders end for that debt, and the person who set it up is told once,
  in their morning email, that reminders to {name} have ended.
- One reminder per account per day at most; the household's existing daily email cap still applies.
- Sent at 09:00 in the sender's time zone, through the notification queue, at the queue's highest rank
  (it replaces `lending_reminder` at rank 1).

### Wording

- Each level has an email subject and body the organisation can edit, with placeholders: {name},
  {amount owed}, {oldest date}, {days late}, {your name}. CountPanda supplies polite default wording for
  each level.
- Under the owner's text, always added and not editable: the stop link and the CountPanda footer.
- The editor shows a preview with sample values. Wording is plain text; links and anything that looks like
  one in the owner's text are removed from what is sent (the loan name rule today).
- WhatsApp: one fixed template per level, with the same placeholders; off until Meta templates exist.

### What the owner sees

- **On a receivable account:** a "Reminders" panel — name, contacts, switch, term, current level and why
  ("oldest unpaid: 1 Nov, 27 days late"), hold, raise, pause until, the next reminder date, and the history
  of what was sent.
- **On a loan:** the same panel replaces today's reminder controls; history shows what went before and after
  the change.
- **Settings → Reminder levels:** the timing table and each level's wording, with a preview.

### Who may do what

- Set up, switch on, hold, raise or pause an account: people with `account.manage` who see full amounts in
  every project the account can be used in. (For a loan, today's rule stays: `transaction.create` and write
  access to the loan's project.)
- Edit levels and wording: people with `account.manage` in the organisation.
- The send re-checks at send time: still switched on, not paused, not stopped, owed > 0, level and repeat
  due, contact present, sender resolves.

### Moving loans over

- One migration adds the setup and settings records, creates a setup for every loan with reminders
  ("automatic" mode becomes switched on), and copies the loan's email, phone, WhatsApp agreement, stops and
  link version onto it. Downgrade copies them back.
- History rows already in the queue for loans stay and still show on the loan.
- A loan already overdue on upgrade day starts at the level its age gives it, and its repeat counts from
  the last loan reminder actually sent — nothing that went out goes again.
- Stop links already sent keep working: a loan link still finds its setup.

### Privacy and the site

- The privacy notice must say, in the same release: contact details of people who owe you are kept on the
  account; reminders go to them only when you switch them on; they can stop them with the link; the record
  of each reminder is kept 13 months.
- Backups carry setups and the organisation's levels and wording, as they carry loans' contacts today.
  A restore brings setups back switched off, until the owner switches them on again (my call — a restored
  copy must not start messaging people).

## Left to the builder

- Table and column names, the exact SQL for oldest-unpaid-charge, and where the levels JSON lives.
- How the stop page tells a loan token from an account token.
- Screen layout details within the panels described.

## Settled after the builder check

Marked *(my call)* where the owner has not decided; the owner can overturn any of them.

- **Loan amount** is what today's loan reminders show: lent − repaid − written off. No interest is added
  (correcting "interest included" above). *(my call: keeps today's behaviour; no accrual rule)*
- **Loan contacts move to the setup for every loan that has any contact**, switched on for "automatic" loans
  and off for "manual" ones. The loan's own contact columns go; the manual "prepare a reminder" button reads
  the setup. Downgrade copies them back. *(my call: contacts live in one place)*
- **Loans part-way through the old schedule**: a loan whose six weekly overdue reminders all went out moves
  over as ended for that due date and stays quiet. Any other overdue loan continues at the level its age
  gives, its repeat counted from the last reminder actually sent. *(my call: nothing that went quiet wakes up)*
- **Loans with no due date** get no reminders, as today.
- **What counts as a charge** *(my call)*:
  - Posted (not draft, not void) entries dated today or earlier; a future-dated entry counts from its date.
  - On the receivable account, an increase is a charge and a decrease a payment, whatever the other side is
    (a move between receivables or a refund counts by its direction).
  - Amounts in the account's currency (the currency balances already use for it).
  - The opening balance is a charge dated **"owed since"**, a date the owner enters when setting up an account
    that has an opening balance; it defaults to the day the account was created.
- **"That debt"** for Final's limit is the oldest unpaid charge: once Final has sent its limit, nothing more
  goes until that charge is paid. *(my call)*
- **First reminder of a new level** goes on the day the level begins, as long as nothing went that day.
  *(my call: the level change is the escalation the owner set)*
- **Heads-up only when nothing is late.** If an earlier charge is already late, an upcoming charge gets no
  heads-up; the late reminder already names the whole amount owed. *(my call: one message a day, one kind)*

## Owner's answers after the builder check

- **The level follows the oldest unpaid charge, and can go down.** When a part payment clears the oldest
  charge, the level is worked out again from the next unpaid charge's age (hold and raise still apply), and
  Final's limit counts afresh for that charge.
- **One set of wording for every debtor**, with two more optional placeholders: {due date} and
  {interest rate}. Both come out blank where they don't apply (rent and customer accounts have no interest
  rate; {due date} is the oldest unpaid charge's due date, or the loan's due date). The defaults are written
  so they read naturally for rent, customers and loans alike.
