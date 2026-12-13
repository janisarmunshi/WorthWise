# Roles, members and invitations: design

Date: 2026-12-13. Covers WorthWise and authYantra (two repos).

## Why

Onboarding the next people has to work without hand-holding, and each person must be able to do exactly
their job and no more. Today an editor can open the authYantra console, editors cannot create accounts
(account creation needs `project.manage`), there is no auditor or member role, removed people lose their
membership row, admins set other people's passwords, and an expired invitation is a dead end.

## Goals

1. Roles with these rights inside WorthWise:

   | Role    | Enter entries | Create accounts | Post JVs only | View reports | Full amounts (secondary view) | Manage projects, members, budgets, vaults |
   |---------|---------------|-----------------|---------------|--------------|-------------------------------|-------------------------------------------|
   | owner   | yes | yes | yes | yes | always | yes |
   | admin   | yes | yes | yes | yes | yes (as today) | yes |
   | editor  | yes | yes | -   | yes | no  | no |
   | member  | yes | no  | -   | yes | no  | no |
   | viewer  | no  | no  | no  | yes | no  | no |
   | auditor | no  | no  | yes | yes | only when an admin turns it on, per person or per project | no |

   - A **JV** is an entry with no line on a cash account (`account.is_cash`: cash, bank, card, wallet).
     An auditor may post, correct and void JVs on any project they can view. Any entry touching a cash
     account is refused for them, with a plain message.
   - Project access (No access / View only / Enter entries / Manage) still decides which projects a
     non-admin sees and writes to. An auditor needs only View only to post JVs on that project.
2. Admins create their own roles in the authYantra console: either tick permissions from the list, or
   copy a built-in role and change it. Custom roles belong to the organization that made them and can be
   assigned like any other role. Built-in roles cannot be deleted.
3. The authYantra console is for owners and admins only. Anyone else who signs in there is sent to
   WorthWise with one line of explanation. WorthWise shows its links to the console to admins only.
4. The console's Members list shows every member, active or removed. **Remove** deactivates the
   membership: the person can no longer sign in to that organization, their entries stay, and an admin
   can restore them. Nothing is deleted.
5. People always set their own password. The console's "add user with a password" becomes an invitation.
6. Pending invitations have a **Resend** button (new link, the old one stops working).
7. An expired invitation link offers **Send me a new link**. The new link goes only to the invited
   address, and requests are rate-limited.

## Non-goals

- No change to how sign-in, tokens or OIDC work. Permissions keep arriving in the token's
  `permissions` claim; WorthWise keeps enforcing them.
- No per-entry approval workflow for auditor JVs.

## Approaches

**Custom roles.** (a) Org-scoped rows in the existing per-app role catalog, looked up before the built-in
rows (chosen). (b) A separate custom-role table in authYantra: more code, same result. (c) Roles stored
in WorthWise: splits the role list across two systems.
The user chose tick-a-list *and* copy-a-role; both edit the same org-scoped row.

**JV rule.** The user chose "no cash/bank lines" over a JV flag: enforced from `account.is_cash`, which
already exists.

**Editor vs member.** The user chose: editor also creates accounts; member enters entries only.

## Design

### authYantra

- Migration: `app_role_permissions.org_id` (nullable). `NULL` rows are the built-in catalog;
  org rows are that org's custom roles or edits. Unique on (app, org, role).
  Token permissions: the org's row for the role if present, else the built-in row.
- **Security fix found on the way:** today the role-permission PUT/DELETE edit the shared catalog, so one
  tenant's admin changes roles for every tenant. They will only write the caller's org rows.
- Built-in catalog (seed): adds `member`, `auditor`, permissions `account.manage` and
  `transaction.journal`; owner/admin get both; editor gets `account.manage`.
- Console admin-only: the console checks the session's org role (owner/admin) or platform admin; others
  see "This console is for administrators. Open WorthWise" and are signed out of the console.
- Members: list includes inactive members (shown as Removed with a Restore button); Remove calls the
  existing deactivate path instead of deleting. The duplicate failing (422) requests are fixed.
- Invitations: `POST /orgs/{org}/invites/{id}/resend` (admin) and public
  `POST /auth/invites/request-new-link` taking the expired token; both reuse the invite email.
  Rate limit: 3 requests per address per hour. The "add user" form is replaced by the invite form.
- Role dropdowns list built-in plus the org's custom roles. A Roles tab per app: list, create (blank or
  copied from a role), edit permissions, delete custom roles.

### WorthWise

- New permissions `account.manage` (accounts create/edit/template; today `project.manage`) and
  `transaction.journal`.
- Transaction create/correct/void: with `transaction.create`, as today. With only `transaction.journal`:
  project must be viewable and no line may be on a cash account; correct/void only for entries without
  cash lines.
- Full amounts for auditors: the existing per-member and per-project "can see full amounts" switch,
  off by default, editable in Members for members whose role carries `transaction.view_shadow`.
- UI: account creation hidden without `account.manage`; entry form for JV-only users offers only
  non-cash accounts and says why; Members/console links only for admins.

## Left to the builder

Exact wording, layout of the Roles tab, the order of work.

## Calls I made (check these)

- Member and auditor keep **View reports** (their reports are already limited to their projects).
- Auditors may correct and void their own and others' JVs, never entries with cash lines.
- Removed people show in Members as "Removed" with Restore, rather than disappearing.
