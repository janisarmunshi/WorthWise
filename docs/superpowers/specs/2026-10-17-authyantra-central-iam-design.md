# authYantra as WorthWise's central IAM — design

Status: reviewed (builder check 2026-10-17, all questions resolved — items marked *my call* are the author's decisions, open to veto) · Date: 2026-10-17 · Scope: Project A of three (A: IAM seam, B: finance engine, C: frontend product)

## 1. Intent

WorthWise is a multi-tenant cloud product. Every person who signs up becomes the owner of their own organization, creates projects inside it, and nobody else sees anything of theirs unless the owner explicitly grants access. Above all tenants sits a product admin (Janisar) with access to everything.

Today WorthWise uses authYantra only to prove *who* a user is, then runs its own disconnected role system; authYantra's organizations, roles, invites and admin console have no effect on WorthWise. The owner wants the opposite: **authYantra is the one place authentication and authorization are controlled for all of their apps**, and WorthWise reaches it seamlessly for a good user experience.

This document fixes the seam so that:

1. authYantra owns identity, tenancy (one org per signup), org membership, org-level roles, the per-app role→permission catalog, and the platform `product_admin` role.
2. WorthWise owns the ledger and two fine-grained toggles only — *which projects* a member can see and *whether they see shadow amounts* — and defers everything else to authYantra, linking into its console without a second login.
3. The four security bugs found in review are closed.

Why now: the finance engine (Project B) adds members-facing features (invitations, project access, vault reveal with step-up) that would otherwise be built twice on the wrong foundation.

## 2. Goals, non-goals, anti-goals

**Goals**
- Signup in WorthWise = a new authYantra organization with the signer as `owner`; no separate "create household" step.
- A WorthWise organization (today's `household`) is keyed to exactly one authYantra org; the token's `org_id` is authoritative for which tenant a request runs against.
- Org membership and org roles are read from authYantra and enforced by WorthWise's existing `require_permission`/RLS machinery via a role→permission catalog that lives in authYantra and is editable there.
- Invite / change role / remove member happen in authYantra; WorthWise shows a read-only roster and a deep link that lands on the right org page with no re-login.
- Project-level access (`member_project_access`) and `can_view_shadow` stay in WorthWise with their own API + UI.
- `product_admin` (app-level role in authYantra) can read and act on any org in WorthWise; every such access is audit-logged in WorthWise.
- Close: refresh/ID tokens accepted as bearer; refresh token usable across clients; logout without revoke; missing profile claims. Add Google + MFA to the OAuth consent flow.
- Deprovisioning: blocking/removing a user in authYantra takes effect in WorthWise within seconds, not at token expiry.

**Non-goals (this project)**
- Per-project or per-resource grants in authYantra (explicitly decided: stays in WorthWise).
- Phone/OTP login, Instagram login, step-up auth (`acr`/`max_age`) — designed for in authYantra later; this project only must not block them.
- BFF/httpOnly-cookie token handling for the SPA (the earlier integration doc wanted it; the SPA-holds-refresh-token model stays, hardened).
- Embedding/theming authYantra's console inside WorthWise (link-out only).

**Anti-goals** (would make this a failure even if it "works")
- Two sources of truth for membership. If WorthWise can still create/alter a membership that authYantra doesn't know about, the design has failed.
- A user locked out of their own data because the two systems disagree after a partial failure (signup creates the org but the WorthWise row fails, or vice versa). Every cross-system write must be idempotent and retryable.
- Making local development depend on a running authYantra. The `dev:` bypass stays, but only when explicitly enabled, never by accident.
- Breaking existing production data: the owner's current household/accounts/transactions must survive the migration intact.

## 3. Constraints

- Both services are FastAPI + SQLAlchemy + Postgres, deployed as systemd+venv on one VPS by `scp`; no Docker, no CI. authYantra has an Alembic chain; WorthWise effectively does not (schema created by `create_all`). Project A must leave WorthWise with a real baseline migration.
- authYantra already has: orgs CRUD, `GET/POST/PATCH/DELETE /orgs/{id}/members`, `POST /orgs/{id}/invite`, `GET /auth/my-orgs`, `POST /auth/switch-org/{id}`, `POST /oauth/revoke`, `POST /auth/logout`, `OrgInvite` with `membership|signup` types, `UserOrganization.role` (free-text, defaults listed as owner|admin|developer|auditor|billing|member), per-org `Role` with an endpoint-CRUDX `permissions` JSON, `RegisteredApp`, audit logs, Google login, TOTP MFA. Reuse these; don't duplicate.
- authYantra's React console (`ui/`) uses React Router with routes `/organizations/:orgId`, `/users`, `/roles`, `/apps`, `/audit`; it is served by the API process on `auth.marketmantra.tech`.
- Tokens: RS256, `iss=https://auth.marketmantra.tech`, `aud=client_id`, 15-min access / 7-day refresh. Access token must stay small enough for an `Authorization` header (< ~4 KB).
- WorthWise's RLS requires the app DB role to be a non-superuser (`ww_app`); any new table needs GRANTs and an RLS policy.

## 4. Decisions (how it gets made)

### 4.1 Tenancy mapping
- `household` table is kept (renaming is churn with no user value in this project) but gains `auth_org_id UUID UNIQUE NOT NULL` referencing the authYantra organization id. The display term in UI/docs becomes **organization**.
- **Signup flow — authYantra owns it** *(my call, consistent with "authYantra is the central app"; the alternative — WorthWise calling a new service endpoint with a second confidential client — was rejected because it puts tenant creation in the consumer app and needs a second client id).* `RegisteredApp` gains `auto_provision_org: bool` (true for WorthWise). When a user completes `/oauth/authorize` for such an app and has **no active membership in any org linked to that app**, authYantra creates an org for them (name = display name or email local-part, slug `ww-<user_id>`), adds them as `owner`, links it to the app (see 4.5), and only then issues the code with that `org_id`. The existing `POST /orgs` (caller becomes owner) is reused internally for this. WorthWise's JIT provisioning then sees a token with an `org_id` it has never seen and creates the `household` with `auth_org_id = org_id`, seeding COA/roles. Idempotent on both sides: authYantra keys on `(app_id, user_id)` link; WorthWise keys on `auth_org_id`. `/oauth/authorize` must **never** fall back to `app.organization_id` (the platform org) — today it does (`routes/oauth.py:212-215`); that fallback is removed.
- **Base currency** *(my call)*: new orgs get `INR` (the product's home market; the current UI already hardcodes it) and it is editable in WorthWise Settings until the first posted transaction.
- The token's `org_id` selects the active WorthWise organization. `X-Household-Id` is removed. **Org switching** *(my call — the existing `POST /auth/switch-org/{id}` cannot be reused as-is: it mints tokens with `aud=ISSUER` via `_issue_tokens`, which WorthWise rejects)*: `switch-org` gains an optional `client_id` form field; when present it validates membership, mints an app-audience token pair exactly like the refresh grant, and records the refresh row with that `app_id`. The SPA org switcher calls it with WorthWise's client id and swaps tokens in place.

### 4.2 Roles and permissions
- authYantra gets a **per-app role catalog**: for `RegisteredApp` WorthWise, a mapping `org_role → [permission strings]` (e.g. `owner → [project.manage, transaction.create, transaction.view_shadow, vault.read, vault.manage, budget.manage, report.view, member.manage]`, `editor → [transaction.create, instrument.manage, report.view]`, `viewer → [report.view]`). Stored as a new table `app_role_permissions(app_id, role, permissions JSON)`; seeded for WorthWise; editable in the authYantra console under the app. (The existing endpoint-CRUDX `Role.permissions` model stays for API-gateway use cases; it is not what WorthWise consumes.)
- Org roles for WorthWise are restricted to `owner | admin | editor | viewer` (validated at `POST /orgs/{id}/members` and `/invite` when the org is a WorthWise tenant). `admin` = everything except deleting the org / transferring ownership.
- **Access token** gains, for the active org: `org_role` (string) and `permissions` (array of the resolved strings from the catalog for the token's `aud`). WorthWise `require_permission` reads `permissions` from the token — no DB lookup, no sync lag. `roles` (global names) stays for backward compat but WorthWise ignores it.
- `product_admin` *(my call: reuse, don't duplicate)*: authYantra already has a platform-wide `super_user` role (`migrations/versions/004_create_super_user.py`, honoured by `AuthService.is_super_user`). No new flag. The token claim `product_admin: true` is emitted when the user holds `super_user`; the console's existing user admin is where it's granted. WorthWise: a product admin may pass `X-Act-As-Org: <org_id>` to operate on any org; `get_context` then sets RLS to that org and writes an `audit_log` row (`actor_sub, target_org, method, path`) for every request. No `X-Act-As-Org` → behaves as a normal member of their own orgs.
- WorthWise's `role` table and `household_member.role_id` become **derived**: on each request `get_context` upserts `household_member` for `(org, sub)` with `org_role` from the token so RLS membership predicates keep working, and deletes the row when authYantra says the membership is gone (see 4.5). `role.permissions` array is no longer consulted for authorization. `DEFAULT_ROLES` seeding is removed.

### 4.3 What stays in WorthWise
- `member_project_access` (which projects, access level) and `household_member.can_view_shadow`: new endpoints `GET/PATCH /members/{sub}/access` (permission `member.manage`), and a Members page listing the roster (from token-side cache + `GET /orgs/{id}/members` proxied through WorthWise so the SPA never calls authYantra's admin API directly) with per-member project checkboxes and the shadow toggle.
- Default for a newly-joined member: access to **no** projects and `can_view_shadow=false` until the owner grants (matches "nobody sees anything unless explicitly given").

### 4.4 Seamless link
- authYantra console accepts `?return_to=<url>` on `/organizations/:orgId` and shows a "← Back to WorthWise" affordance; `return_to` must be an exact match against the org's registered app `redirect_uris` origins (open-redirect guard).
- WorthWise Members page: "Manage members & roles in authYantra →" → `https://auth.marketmantra.tech/organizations/{auth_org_id}?return_to=https://worthwise.marketmantra.tech/members`. Same browser session cookie on `auth.marketmantra.tech` means no re-login; if the console session expired it shows its login and then honors `return_to`.
- The consent page becomes a proper hosted login (today Register lives only on `LoginPage.tsx`, and `OAuthConsentPage.tsx` is password-only): tabs Login / Register, buttons for Google (reuse `GoogleCallbackPage` flow, finishing by redirecting back into the pending `/oauth/authorize` with the fresh token), and an MFA step (reuse `/auth/mfa-challenge`) instead of the current "MFA required — log in from the main page" rejection.

### 4.5 Deprovisioning and cache invalidation
- **Tenant↔app link** *(my call — nothing today says "this org is a WorthWise tenant": `RegisteredApp` and `OrgWebhook` are per-org and tenant orgs own neither)*: new table `app_tenants(app_id, org_id, created_at, PK(app_id, org_id))`, written by the auto-provision step in 4.1 and by a one-off backfill for existing tenants. It is the key for: WorthWise role validation on `/orgs/{id}/members` and `/invite` (only when the org is in `app_tenants` for an app with a role catalog), webhook routing, and the console's "Apps using this org" panel.
- **Webhooks** *(my call)*: one app-level `webhook_url` + `webhook_secret` (Fernet-encrypted at rest like `OrgWebhook.secret`) on `RegisteredApp`, not a per-tenant `OrgWebhook`. authYantra fires `member.removed`, `member.role_changed`, `user.blocked`, `user.deleted`, `org.deleted` to every app linked to the org via `app_tenants`, reusing `WebhookService` delivery, signed HMAC-SHA256 over body with a timestamp header and 5-min replay window.
- WorthWise `POST /webhooks/authyantra`: verifies signature, then deletes/updates `household_member`, and inserts the token's `jti`-independent **revocation marker** `(sub, org_id, not_before=now)`; `get_claims` rejects any token for that `(sub, org)` with `iat < not_before`. This bounds the damage of a 15-minute access token without introspecting every request.
- Grant changes also bump a per-org `permissions_version`; WorthWise ignores it in v1 (token carries permissions already) — reserved.

### 4.6 Security fixes (all in this project)
1. WorthWise `verify_access_token`: require `type == "access"`; reject if absent. ID tokens (no `type`) and refresh tokens are therefore rejected.
2. authYantra `RefreshToken` gains `app_id`; the refresh grant rejects a token whose `app_id` ≠ the calling client's app. `/oauth/revoke` and `/auth/logout` revoke by hash as today.
3. WorthWise SPA `signOut` calls `POST /oauth/revoke` with the refresh token (best-effort, then clears local state). Optionally `POST /auth/logout-all` from a "sign out everywhere" action.
4. Access token adds `name`, `picture`, `email_verified` (from `User`); `phone_number` is omitted until phone login exists. `TokenClaims.from_payload` tolerates absence.
5. `expires_in` in the token response must equal the JWT `exp − iat`; use the app's `access_token_lifetime` for both.
6. WorthWise `dev_auth_enabled` requires an explicit `WW_DEV_AUTH_BYPASS=true` in addition to `WW_ENV=development`; production config asserts it is false at startup.
7. Client id, issuer, JWKS URL come from one place per service (`.env`); the hardcoded id is removed from scripts in favor of an env/arg. Discovery `issuer` returns `settings.ISSUER`, not `request.base_url`.
8. WorthWise adds `audit_log` (append-only, household-scoped + product-admin rows) with entries for: login (first request of a new `jti`), member access changes, product-admin acting-as, and — for Project B to use — vault reveals.

### 4.7 Data migration (production)
- Existing production state: one or two households created this session by the owner. Migration script: for each `household` without `auth_org_id`, create the authYantra org (slug `ww-<owner sub>`), add the owner as `owner`, backfill `auth_org_id`. Existing `household_member` rows are kept and re-derived on next request. Run once, idempotent.
- **Alembic state (verified on production 2026-10-17):** WorthWise *does* have a chain (`0001_foundation_baseline`, `0002_add_budget_table`) and production is stamped at `0002`, but the live schema is **ahead** of it — `category_budget`, `payee`, `rule`, `instrument`, `vault`, `account.opening_balance`, `transaction.payee_id` were added by `create_all`/manual `ALTER`. So: write `0003_catchup` that creates those objects guarded with `IF NOT EXISTS` / inspector checks (so it is a no-op on prod and real on a fresh DB), then `0004_central_iam` for `household.auth_org_id`, `audit_log`, `token_revocation`, dropping `DEFAULT_ROLES` seeding. From here on every schema change ships as a migration; `dev_bootstrap.py` is demoted to "fresh local DB only".

### 4.8 Local development
- A `make seed-local` for authYantra (local org, WorthWise app client, one owner) so a developer can run both services; the `dev:` bypass remains the fast path with the explicit flag.

## 5. Left to the builder
- Exact shape of the per-app role catalog admin UI in the authYantra console (table on the app detail page is sufficient).
- Webhook delivery retries/backoff and the outbox table, as long as delivery is at-least-once and WorthWise's handler is idempotent.
- Whether `token_revocation` lives in Postgres or Redis (Redis is available at `127.0.0.1:6379`); Postgres is acceptable at current scale.
- Token size management if `permissions` grows (fallback: a `permissions_hash` claim + `GET /me/permissions`), only if measured > 3 KB.
- Test strategy details; at minimum: contract tests for token claims, an end-to-end signup→org→login test against a local authYantra, and RLS tests proving a non-member sees nothing and a product admin sees everything with an audit row.

## 6. Acceptance (what "done" looks like)
1. A brand-new user registers on the consent page, lands in WorthWise, and already has an organization they own — no manual household step. The org is visible in the authYantra console.
2. Owner clicks "Manage members in authYantra →", invites a second email as `editor`, returns via the back link. The invitee accepts, logs in, sees the org but **no projects** until the owner ticks a project on WorthWise's Members page. Shadow amounts stay hidden until toggled.
3. Changing the editor to `viewer` in authYantra removes their ability to create transactions on the next request without logout. Removing them blocks their current token within seconds.
4. Presenting a refresh token or ID token as a bearer returns 401. A WorthWise refresh token cannot mint tokens for another client. Sign-out revokes the refresh token server-side.
5. Google sign-in and a TOTP-enabled account both complete the OAuth consent flow into WorthWise.
6. The product admin can open any org with `X-Act-As-Org` and each request appears in `audit_log`.
7. Existing production household, accounts and transactions are intact and reachable by the owner after migration.
