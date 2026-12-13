# Roles, Members and Invitations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** WorthWise roles owner/admin/editor/member/viewer/auditor plus org-made custom roles, an admin-only authYantra console, non-destructive member removal, self-set passwords, and resendable invitations.

**Architecture:** authYantra stays the source of roles: its per-app role catalog gains org-scoped rows (custom roles and edits), and the token's `permissions` claim carries the result. WorthWise enforces two new permissions (`account.manage`, `transaction.journal`) and keeps the existing per-member/per-project "full amounts" switch for the auditor's secondary view.

**Tech Stack:** authYantra: FastAPI, SQLAlchemy async, Alembic, React/Vite/react-query (repo `C:\Janisar\Projects\MarketMantra\authYantra`). WorthWise: FastAPI, Postgres RLS, React/Vite (this repo).

**Spec:** `docs/superpowers/specs/2026-12-13-roles-members-invites-design.md`

## Global Constraints

- No change to sign-in, OIDC or token format; permissions keep arriving in the `permissions` claim.
- Never delete users or entries when removing a member; removal is `user_organizations.is_active = false`.
- Nothing hard-coded per currency/locale (WorthWise `test_independence`).
- The console bundle must be built with `ui/.env.production` (empty `VITE_API_URL`); grep the bundle for `localhost` before deploying.
- Role names are 1-50 characters; built-in roles: owner, admin, editor, member, viewer, auditor.
- Invite link requests: at most 3 per invited address per hour.

## Review Focus

1. A JV-only user correcting or voiding an entry that has a cash line, or a correction that *adds* a cash line: must be refused (test in Task 8).
2. An org admin editing or deleting a built-in role must affect only their org; deleting their edit restores the default (Task 1).
3. A removed member with a still-valid WorthWise token: the next token refresh/authorize must fail for that org (Task 3).
4. Registering with an expired invite must not create a silent org-less account; it says the link expired and offers a new one (Task 4).
5. Removing or demoting the last active owner stays refused (existing rule, re-checked in Task 3).

---

## authYantra (repo `C:\Janisar\Projects\MarketMantra\authYantra`, tests in `auth-service/tests`)

### Task 1: Org-scoped role catalog, new built-in roles, catalog security fix

**Files:**
- Create: `auth-service/migrations/versions/010_org_role_catalog.py`
- Modify: `auth-service/models.py` (`AppRolePermission`), `auth-service/services/permission_service.py:~185`, `auth-service/routes/app_roles.py`, `auth-service/scripts/seed_worthwise_role_catalog.py`
- Test: `auth-service/tests/test_app_role_catalog.py`

**Interfaces:**
- Produces: `AppRolePermission.org_id: UUID | None` (NULL = built-in); unique (`app_id`, `org_id`, `role`) with a partial unique index for NULL org.
- Produces: `GET /orgs/{org}/apps/{app}/role-permissions` -> `[{role, permissions, builtin: bool, customized: bool}]` (built-in merged with the org's rows).
- Produces: `PUT .../role-permissions/{role}` writes only the org row; `DELETE` deletes only the org row (404 if none); built-in rows are never written through the API.
- Produces: seed `DEFAULT_ROLE_PERMISSIONS` = owner/admin: manager perms + `account.manage`, `transaction.journal`; editor: `transaction.create`, `account.manage`, `instrument.manage`, `report.view`; member: `transaction.create`, `report.view`; viewer: `report.view`; auditor: `transaction.journal`, `report.view`, `transaction.view_shadow`.

- [ ] Step 1: tests: `test_org_row_overrides_builtin_in_token`, `test_put_in_org_a_does_not_change_org_b`, `test_delete_restores_builtin`, `test_custom_role_permissions_reach_token`, `test_builtin_cannot_be_deleted_globally`.
- [ ] Step 2: run, expect FAIL.
- [ ] Step 3: migration + model + lookup (org row first, then `org_id IS NULL`) + routes scoped to `org_id`; seed upserts `org_id IS NULL` rows.
- [ ] Step 4: run the file and the whole suite, expect PASS.
- [ ] Step 5: commit `feat(roles): org-scoped WorthWise roles; member and auditor; catalog edits stay in their org`.

### Task 2: Console for owners/admins only

**Files:**
- Modify: `auth-service/routes/auth.py` (new `GET /auth/console-access`), `ui/src/App.tsx` (`RequireAuth`), `ui/src/api/auth.ts`
- Create: `ui/src/pages/auth/NotAdminPage.tsx`
- Test: `auth-service/tests/test_console_access.py`, `ui/src/pages/auth/__tests__/consoleAccess.test.tsx`

**Interfaces:**
- Produces: `GET /auth/console-access` -> `{allowed: bool}`; true for platform super user or an active owner/admin membership in any org.
- `RequireAuth` asks it once after sign-in; when false renders `NotAdminPage` ("This console is for administrators." + "Open WorthWise" link to `VITE_WORTHWISE_URL` + Sign out). Public routes (login, consent, accept-invite, reset) are unaffected.

- [ ] Steps: tests (editor -> false, admin -> true, super user -> true; UI shows the page for false) -> fail -> implement -> pass -> commit `feat(console): only owners and admins can use the console`.

### Task 3: Members list and non-destructive removal

**Files:**
- Modify: `auth-service/routes/organizations.py` (`list_members` include inactive; `DELETE /orgs/{org}/members/{user}` deactivates), `ui/src/pages/organizations/OrganizationDetailPage.tsx` (`MembersTab`), `ui/src/api/organizations.ts`
- Test: `auth-service/tests/test_member_removal.py`

**Interfaces:**
- `DELETE` sets `is_active=false` (same last-owner guard and audit `org.member_removed`); `PATCH {is_active: true}` restores.
- Members table shows every member; removed rows greyed with "Removed" and **Restore**; Remove asks to confirm in-page (no browser dialog).
- First reproduce "existing members not shown" in the simulation; fix what it shows.

- [ ] Steps: tests (`test_remove_keeps_row_and_blocks_tokens`, `test_restore`, `test_last_owner_still_protected`) -> fail -> implement -> pass -> commit `fix(members): show all members; removing locks the person out and keeps their data`.

### Task 4: Resend and request-new-link

**Files:**
- Modify: `auth-service/routes/organizations.py` (`POST /orgs/{org}/invites/{invite_id}/resend`), `auth-service/routes/auth.py` (`POST /auth/invites/request-new-link`; `register` and `accept-invite` report an expired invite as 410 `{"detail": "invite_expired"}`), `ui/src/pages/organizations/OrganizationDetailPage.tsx` (Resend button), `ui/src/pages/auth/AcceptInvitePage.tsx`, `ui/src/pages/auth/LoginPage.tsx`
- Test: `auth-service/tests/test_invite_links.py`, `ui/src/pages/auth/__tests__/acceptInvite.test.tsx`

**Interfaces:**
- Resend: admin only; marks the old invite used, creates a new token with the same email/role/type, emails it in the background, returns the new invite.
- Request-new-link: body `{token}`; looks the invite up by hash even when expired; if not yet accepted, re-issues to the *stored* address; always answers `{"sent": true}` (no address disclosure); 429 after 3 per address per hour.
- UI: expired state shows "This invitation has expired." + **Send me a new link**.

- [ ] Steps: tests (`test_resend_invalidates_old_token`, `test_request_new_link_for_expired`, `test_request_new_link_rate_limited`, `test_register_with_expired_invite_is_refused`) -> fail -> implement -> pass -> commit `feat(invites): resend, and new link on request when expired`.

### Task 5: People set their own passwords; role pickers list custom roles; Roles tab

**Files:**
- Modify: `ui/src/pages/users/UsersPage.tsx` (replace the create-with-password form by the invite form), `ui/src/constants/orgRoles.ts` (built-in hints for member/auditor), `ui/src/pages/organizations/OrganizationDetailPage.tsx` (role selects use the fetched catalog; new **Roles** tab), `ui/src/api/organizations.ts`
- Create: `ui/src/lib/roleCatalog.ts` (`PERMISSION_LABELS`, `copyRole(source, name)`, `rolesForSelect(catalog)`)
- Test: `ui/src/lib/__tests__/roleCatalog.test.ts`

**Interfaces:**
- Consumes Task 1 endpoints.
- Roles tab: list (built-in marked), **New role** (blank or "copy from"), tick permissions with plain labels, Save, Delete (custom) / Reset to default (edited built-in).

- [ ] Steps: tests for `copyRole`/`rolesForSelect` -> fail -> implement -> pass -> type check, build, grep bundle -> commit `feat(console): custom roles and invite-only user creation`.

## WorthWise (this repo)

### Task 6: `account.manage`

**Files:**
- Modify: `backend/app/api/v1/accounts.py` (the four `project.manage` guards at 340/374/391/493 -> `account.manage`), `backend/app/core/security.py` (`_OWNER_PERMS`, `DEV_ROLE_PERMISSIONS` incl. member/auditor), `frontend/src/lib/permissions.ts` (`canManageAccounts`), account UI entry points
- Test: `backend/tests/integration/test_accounts_api.py`, `frontend/src/lib/__tests__/permissions.test.ts`

- [ ] Steps: tests (`test_editor_creates_account`, `test_member_cannot_create_account`) -> fail -> implement -> pass -> commit `feat(roles): editors create accounts, members only enter entries`.

### Task 7: JV-only entries (`transaction.journal`)

**Files:**
- Modify: `backend/app/api/deps.py` (`require_any_permission(*perms)`, `RequestContext.require_entry_rights(project_id, account_ids)`), `backend/app/api/v1/transactions.py` (create/edit/post/void/correct/reverse/attachment)
- Test: `backend/tests/integration/test_journal_only.py`

**Interfaces:**
- `require_entry_rights`: with `transaction.create` -> `require_project_write` (unchanged). With only `transaction.journal` -> project viewable and none of `account_ids` has `is_cash`; else 403 `"auditors can post journal entries only: remove the cash or bank line"`.
- For void/edit/correct/reverse the check covers the existing lines and any new lines.

- [ ] Steps: tests (`test_auditor_posts_non_cash_jv`, `test_auditor_refused_cash_line`, `test_auditor_cannot_correct_into_cash`, `test_auditor_cannot_void_cash_entry`, `test_auditor_needs_only_view_access`) -> fail -> implement -> pass -> commit `feat(roles): auditors post journal entries without cash lines`.

### Task 8: WorthWise screens follow the roles

**Files:**
- Modify: `frontend/src/components/Members.tsx` (full-amounts switch per member and per project; console link only with `member.manage`), `frontend/src/components/Transactions.tsx` + account picker (JV-only users: cash accounts disabled with a one-line reason), `frontend/src/components/OrgSwitcher.tsx`/`Profile.tsx` console links only for admins, `backend/app/api/v1/members.py` if the switch is not yet exposed
- Test: `frontend/src/lib/__tests__/permissions.test.ts`, backend member test if the API changes

- [ ] Steps: tests -> fail -> implement -> pass -> full frontend suite, type check, build -> commit `feat(ui): screens follow the new roles`.

### Task 9: Simulate end to end, then release

- [ ] Local simulation (scratchpad `sim/`): owner invites an editor, member, viewer, auditor; each signs up from the link and lands in WorthWise; check each right in the role table; auditor JV ok / cash refused; full amounts off until switched on; editor opening the console sees the admin-only page; remove + restore; resend; expired link -> new link.
- [ ] Production, after the user says deploy: back up `authyantra_prod` (`pg_dump`), rehearse migration 010 on a copy, run it, re-seed the catalog, replace backend files + console static, restart; deploy WorthWise backend + web; verify.
