# Category, payee and rule names stay with their projects — design

Date: 2026-12-22. Status: proposed.

## Why

A member who can open only some projects should not learn where the rest of the family's money goes.
Since 2026-12-21, banks and cards used only in projects they can't open are left out for them
(`app/services/account_visibility.py`). Category names, payee names, rules and category budget lines
still show to everyone, so a helper on "Home" can read "Dr Mehta", "Medical" or a rule that sorts
one into the other, even when every such entry is in a project they can't open. The family-budget
article tells readers this today; once this ships, the article is softened to match.

"Closed project" here means a project the person can't open (no grant), not an archived one.

## Goals

- A limited member (anyone who does not see every project) sees a category or payee only if it is
  used in a project they can open, or nobody has used it yet.
- They see a rule only if they made it, or it mentions nothing hidden from them.
- They see a category budget line only if they can see its category.
- Nothing they type or click tells them that a hidden name exists.

## Non-goals

- Owners, admins and all-projects nominees see everything, as today.
- Templates with no project are shared with everyone on purpose: what they use counts as visible
  to everyone.
- Amounts: budget activity is already limited to open projects, and the budget summary is already
  owners-only. No change.
- Free-text `counterparty` on old entries: it shows only on entries in projects you can open.

## Approaches (owner chose A for rules)

- **A. Rules show only what you can see** (chosen). You see rules you made and rules that mention
  nothing hidden. Statement import runs only the rules you can see.
- B. Only people who see every project see rules. Simpler, but helpers lose rules entirely.

## Design

### Categories
`hidden_account_ids` stops limiting itself to banks and cards (`HOLDS_MONEY`): income and spending
accounts used only in closed projects are hidden too. Unused accounts and headings above a
visible account stay, as today. Template lines count as uses: a template's project, or "every
project" when it has none. Everything that already calls `hidden_account_ids` or
`assert_visible_accounts` (account list, entries, imports, deposits, reports) picks this up.

### Payees
New `hidden_payee_ids(ctx)` in the same module: payees whose uses (entries, recurring entries,
templates as above) are all in closed projects. `GET /payees` leaves them out. `POST /payees` with
the name of a hidden payee returns that payee instead of answering "already exists": the person
typed the name, so nothing leaks, and the payee becomes visible once they use it in an open
project. Looking up or using a hidden payee by id answers as if it didn't exist.

### Rules
A new nullable `rule.created_by` (migration 0032; existing rules have none, so they count as
someone else's). A limited member sees a rule when they made it, or when:
- none of the account ids in its conditions or actions is hidden from them, and
- no payee condition could match a hidden payee name, compared without case: `is` and `one_of`
  by equality, `contains` either way round, `regex` by searching the hidden names.

Hidden rules are left out of `GET /rules`, answer 404 to read, change and delete, and are not run
by that person's statement imports.

### Category budgets
`GET /category-budgets` leaves out lines whose category is hidden. `PUT` on a hidden category
answers with the existing 404 message.

### App
No new screens: lists simply get shorter. The import preview no longer suggests a hidden category.

### Article
After deploy: soften the family-budget article's sentence that says these names are visible to
everyone you invite.

## Testing

Server integration tests against a household with "Home" and "Personal", and a helper on Home:
hidden and visible categories, payees and rules; creating a payee whose name is hidden; a rule the
helper made that mentions a hidden name stays theirs; budget lines; import ignoring a hidden rule;
an owner sees everything. Full server and app suites before merge. One independent review of the
branch at the end, since this is privacy logic.

## Left to the builder

Exact query shapes, and whether payee and account visibility share one pass over uses.
