# Referrals and nominee access: design

Date: 2026-12-13. WorthWise only (authYantra unchanged).

## Why

Referrals: people who like WorthWise should find it easy to bring family and friends, and the team should
see which sign-ups came through someone. Nominee access: families with money in several countries need
a trusted person to reach the books and vault if something happens to the owner.

## Decisions (from the user)

- Nominee access opens on **request + waiting period** and also on **owner inactivity**.
- A nominee gets **read-only access to everything**: all projects, full amounts, vault contents, export.
- The **owner picks the waiting period per nominee** (1, 7, 14 or 30 days; default 7).
- People see **how many joined through their link**. No rewards (the product is free).

## Referrals

- Every account gets a short personal code; the share link is `worthwise.marketmantra.tech/?ref=CODE`.
- The first `?ref=` a visitor sees is kept in their browser (like `?src=`) and recorded after sign-up as
  "referred by" (first touch; only in the account's first day; never yourself). A referred sign-up with no
  campaign source is counted under the source `referral` on the Sign-ups screen.
- Profile: "Your invite link" with Copy, and "N people joined through your link".
- Prompts: a dashboard card "Invite a family member" while the organisation has only one member, and after
  the first entry. Admins go to Members ▸ Invite a person; others get their share link.

## Nominee access

### Owner (Profile ▸ Nominees; owners only)

- Add a nominee: email, waiting period (1/7/14/30 days, default 7), and optionally "open after I'm inactive
  for" 30/60/90/180 days (default off).
- WorthWise emails the nominee a link to accept. They sign in (or create a free account) and accept, which
  proves they hold that mailbox and ties the nomination to their account.
- The list shows each nominee's state: invited, ready, access requested (opens on date), access open,
  with Refuse (cancels a request) and Remove.

### Opening access

- **Request:** the nominee presses "Request access". The owner is emailed and sees a notice in WorthWise;
  unless the owner refuses within the waiting period, access opens and the nominee is emailed.
- **Inactivity:** if enabled and the owner has not used WorthWise for the chosen time, the owner is emailed a
  warning and the waiting period starts; any visit by the owner cancels it; otherwise access opens.
- The background timer (every 15 minutes) opens due access and sends the inactivity warnings.
- Any owner of the organisation counts as the owner for activity and refusals.

### Nominee view

- Signed in with their own account, a nominee sees "You are a nominee for <organisation>" in Profile with
  Request access, or Open when access is open.
- Opening switches WorthWise into a read-only view of that organisation, with a banner saying so. They can
  read every report and entry, see full amounts, open vault items and export. Every change is refused by
  the server. Their own organisation is one click away.

### Email

WorthWise gets its own mail settings (the same marketyantra.com mail server authYantra uses), configured on
the server only. Messages: nomination (with accept link), request made (to owner), access opened (to nominee),
inactivity warning (to owner), request refused (to nominee).

## Approaches considered

- **Nominee as a WorthWise-only read-only view (chosen):** no authYantra membership is created, so nothing
  depends on the owner being present to approve anything in authYantra.
- Making the nominee an authYantra member when access opens: needs WorthWise to change authYantra
  memberships on its own, a new service credential and a cross-system failure mode.

## Calls I made (check these)

- Nominee identity is proven by accepting the emailed link (WorthWise does not verify sign-up emails).
- Inactivity choices 30/60/90/180 days; off unless the owner turns it on.
- Removing a nominee or refusing a request closes access immediately, also after it opened.
- Everything a nominee opens (especially vault items) is written to the activity log.
