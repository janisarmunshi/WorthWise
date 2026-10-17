# authYantra Central IAM Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make authYantra the single source of identity, tenancy, org membership and org roles for WorthWise, close the four token/session security bugs, and keep project-level access + shadow visibility inside WorthWise with a seamless link to authYantra's console.

**Architecture:** authYantra auto-provisions one organization per WorthWise signup during `/oauth/authorize`, links it to the app via `app_tenants`, and issues access tokens carrying `org_id`, `org_role`, resolved `permissions` (from a per-app role catalog) and `product_admin`. WorthWise derives its tenant and permissions purely from the token, mirrors membership rows for RLS, enforces project access/shadow toggles itself, and receives signed webhooks to revoke access immediately. Both services keep their existing FastAPI/SQLAlchemy/Alembic structure; nothing moves between repos.

**Tech Stack:** FastAPI, SQLAlchemy 2 (async), Alembic, python-jose (RS256), httpx, Postgres (authYantra prod + WorthWise prod), sqlite+aiosqlite (authYantra unit tests), React 19 + TypeScript + Vite + TanStack Query (WorthWise SPA), React Router (authYantra console).

**Spec:** `docs/superpowers/specs/2026-10-17-authyantra-central-iam-design.md`

Paths: `AY/` = `C:\Janisar\Projects\MarketMantra\authYantra\auth-service`, `AYUI/` = `C:\Janisar\Projects\MarketMantra\authYantra\ui`, `WW/` = `C:\Janisar\Projects\MarketMantra\wothWise\backend`, `WWUI/` = `C:\Janisar\Projects\MarketMantra\wothWise\frontend`. Each repo is committed separately (both are git repos).

## Global Constraints

- Access tokens are RS256, `iss = settings.ISSUER` (`https://auth.marketmantra.tech` in prod), `aud = client_id`; the serialized token must stay under 3 KB (spec §3 / §5 fallback).
- WorthWise org roles are exactly `owner | admin | editor | viewer` (spec §4.2); `admin` resolves to the same WorthWise permissions as `owner`.
- Default role→permission catalog for WorthWise (spec §4.2): `owner`/`admin` → `["project.manage","transaction.create","transaction.view_shadow","instrument.manage","vault.read","vault.manage","budget.manage","report.view","member.manage"]`; `editor` → `["transaction.create","instrument.manage","report.view"]`; `viewer` → `["report.view"]`.
- New WorthWise orgs default `base_currency = "INR"` (spec §4.1).
- A newly joined member has access to **no** projects and `can_view_shadow = false` until granted (spec §4.3).
- Webhook signature: `X-AuthYantra-Signature-256` = HMAC-SHA256 hex over raw body; `X-AuthYantra-Timestamp` = unix seconds; receiver rejects |now − ts| > 300 s (spec §4.5).
- WorthWise `dev:` bypass requires **both** `WW_ENV=development` and `WW_DEV_AUTH_BYPASS=true` (spec §4.6.6).
- No `Base.metadata.create_all` against production from here on; every schema change is an Alembic migration in both repos (spec §4.7).
- Existing production household/accounts/transactions must remain intact and reachable by their owner (spec §2 anti-goals, §6.7).

## Review Focus

Failure modes the spec implies but tests below do not fully exercise; each has a pinning test added to its owning task:

1. A user removed from an org keeps a still-valid 15-minute token and calls WorthWise → must get 403 (membership gone), never 500. *(Task 10)*
2. Two concurrent first logins for the same new user → exactly one org, one `app_tenants` row, one household. *(Task 3: unique index; Task 10: idempotent upsert)*
3. A webhook replayed after 5 minutes, or with a tampered body, is rejected with 401 and changes nothing. *(Task 12)*
4. `return_to` pointing at an origin not registered for any app linked to the org is ignored and the console stays on its own page. *(Task 6)*
5. A token issued in the same second as a revocation marker: `iat == not_before` is accepted (strict `<`), and access is still denied because the membership row was deleted by the webhook. *(Task 10)*

---

### Task 1: authYantra token hardening (refresh `app_id`, profile claims, consistent `expires_in`, fixed issuer)

**Files:**
- Modify: `AY/models.py:220-229` (RefreshToken)
- Modify: `AY/services/token_service.py:82-123`
- Modify: `AY/routes/oauth.py` (token endpoint ~lines 239-410; discovery ~102-125)
- Modify: `AY/routes/auth.py:56-66` (`_issue_tokens`)
- Create: `AY/migrations/versions/009_central_iam.py` (shared by Tasks 1–5; each task appends to it)
- Test: `AY/tests/test_central_iam_tokens.py`

**Interfaces:**
- Produces: `RefreshToken.app_id: UUID | None` (FK `registered_apps.id`, nullable for first-party sessions). `TokenService.create_access_token(user_id, organization_id, roles, email=None, aud=None, *, name=None, picture=None, email_verified=False, org_role=None, permissions=None, product_admin=False) -> str` — new keyword-only claims; all optional so existing callers compile. `TokenService.create_refresh_token(user_id, organization_id, aud=None) -> str` unchanged.

- [ ] **Step 1: Write failing tests** in `AY/tests/test_central_iam_tokens.py` using the `test_db`/`client` fixture pattern from `tests/test_auth.py`:

```python
def test_access_token_carries_profile_claims():
    tok = TokenService.create_access_token(uid, oid, [], email="a@b.c", aud="client_x",
        name="Ann", picture="https://p/x.png", email_verified=True)
    p = TokenService.verify_access_token(tok)
    assert p["name"] == "Ann" and p["picture"] == "https://p/x.png" and p["email_verified"] is True

def test_refresh_grant_rejects_other_clients_token(client, test_db, two_public_apps, user_with_membership):
    # obtain refresh token via authorization_code for app A (helper issues code directly in DB)
    r = client.post("/oauth/token", data={"grant_type":"refresh_token","refresh_token":rt_a,"client_id":app_b.client_id})
    assert r.status_code == 400 and "client" in r.json()["detail"].lower()

def test_expires_in_matches_jwt_exp(client, ...):
    body = client.post("/oauth/token", data={...authorization_code...}).json()
    p = jwt.get_unverified_claims(body["access_token"])
    assert body["expires_in"] == p["exp"] - p["iat"]

def test_discovery_issuer_is_fixed_setting(client):
    assert client.get("/.well-known/openid-configuration").json()["issuer"] == settings.ISSUER
```

- [ ] **Step 2: Run** `cd AY && pytest tests/test_central_iam_tokens.py -v` → FAIL (`app_id` missing / `name` missing / issuer mismatch).

- [ ] **Step 3: Implement.** Add `app_id` column to `RefreshToken`. Extend `create_access_token` signature as above, adding each claim to `data` only when not `None`/`False` (keeps tokens small). In the `/oauth/token` auth-code and refresh branches: pass `app_id=app.id` when creating `RefreshToken` rows; in the refresh branch reject when `rt.app_id is not None and rt.app_id != app.id` with 400 `"refresh token was not issued to this client"`; compute `expires_in = app.access_token_lifetime` and pass `expires_delta=timedelta(seconds=app.access_token_lifetime)` into token creation (add an optional `expires_delta` kwarg to `create_access_token`). In discovery, replace `base = str(request.base_url)...` for the `issuer` field with `settings.ISSUER` (endpoint URLs may keep `base`). Pass `name=user.display_name, picture=user.avatar_url, email_verified=user.email_verified` wherever a user-bound access token is created (`oauth.py` auth-code + refresh branches, `auth.py _issue_tokens`).

- [ ] **Step 4: Migration.** Create `009_central_iam.py` with `revision = "009_central_iam"`, `down_revision = "008_phases1_to_4_enhancements"`; in `upgrade()` add `refresh_tokens.app_id UUID NULL REFERENCES registered_apps(id) ON DELETE SET NULL` + index. (Later tasks append their DDL to this same file.)

- [ ] **Step 5: Run** `pytest tests/test_central_iam_tokens.py tests/test_auth.py -v` → PASS.

- [ ] **Step 6: Commit** `git -C AY add -A && git -C AY commit -m "feat(iam): bind refresh tokens to app, add profile claims, fix expires_in and issuer"`

---

### Task 2: Per-app role→permission catalog and resolved claims

**Files:**
- Modify: `AY/models.py` (add `AppRolePermission`)
- Create: `AY/routes/app_roles.py`
- Modify: `AY/main.py:141-154` (include router)
- Modify: `AY/services/token_service.py` (no change beyond Task 1), `AY/routes/oauth.py` auth-code + refresh branches, `AY/routes/auth.py _issue_tokens`
- Create: `AY/services/permission_service.py`
- Modify: `AY/migrations/versions/009_central_iam.py`
- Create: `AY/scripts/seed_worthwise_role_catalog.py`
- Test: `AY/tests/test_app_role_catalog.py`

**Interfaces:**
- Produces: table `app_role_permissions(id UUID PK, app_id FK registered_apps, role VARCHAR(50), permissions JSON list[str], UNIQUE(app_id, role))`. `PermissionService.resolve(db, *, app_id: UUID, user_id: UUID, org_id: UUID) -> tuple[str | None, list[str], bool]` returning `(org_role, permissions, product_admin)` where `org_role` is `UserOrganization.role` for `(user, org)` or `None`, `permissions` is the catalog entry for that role (empty list if none), and `product_admin` is `AuthService.is_super_user(...)` evaluated against the user's **own** default org (the role lives in the super org). Routes: `GET /orgs/{org_id}/apps/{app_id}/role-permissions`, `PUT /orgs/{org_id}/apps/{app_id}/role-permissions/{role}` body `{"permissions": [...]}` (org admin or super user), `DELETE .../{role}`.

- [ ] **Step 1: Write failing tests** `AY/tests/test_app_role_catalog.py`:

```python
async def test_resolve_returns_role_and_catalog_permissions(test_db, app_with_catalog, member_editor):
    role, perms, pa = await PermissionService.resolve(test_db, app_id=app.id, user_id=u.id, org_id=org.id)
    assert role == "editor" and perms == ["transaction.create","instrument.manage","report.view"] and pa is False

async def test_resolve_non_member_has_no_role(test_db, ...):
    assert (await PermissionService.resolve(test_db, app_id=app.id, user_id=stranger.id, org_id=org.id))[0] is None

def test_put_role_permissions_requires_org_admin(client, ...):
    assert client.put(f"/orgs/{org.id}/apps/{app.id}/role-permissions/editor", json={"permissions":["x"]},
                      headers=member_headers).status_code == 403

def test_auth_code_token_carries_resolved_permissions(client, ...):
    p = jwt.get_unverified_claims(token_from_code_flow)
    assert p["org_role"] == "owner" and "transaction.view_shadow" in p["permissions"] and p["product_admin"] is False
```

- [ ] **Step 2: Run** → FAIL (`AppRolePermission` undefined).
- [ ] **Step 3: Implement** model, `PermissionService.resolve`, routes (guard with existing `_assert_org_admin` from `routes/organizations.py:102`), and call `resolve` in the three token-issuing sites, passing results as `org_role=`, `permissions=`, `product_admin=`. Append `app_role_permissions` DDL to `009_central_iam.py`.
- [ ] **Step 4: Seed script** `scripts/seed_worthwise_role_catalog.py` taking `--client-id` (default from `AUTHYANTRA_WORTHWISE_CLIENT_ID` env) and upserting the four rows from Global Constraints. Idempotent.
- [ ] **Step 5: Run** full `pytest -v` → PASS.
- [ ] **Step 6: Commit** `feat(iam): per-app role catalog and resolved permission claims`

---

### Task 3: Tenant↔app link and auto-provisioning in `/oauth/authorize`

**Files:**
- Modify: `AY/models.py` (add `AppTenant`; add `RegisteredApp.auto_provision_org: bool default False`)
- Create: `AY/services/tenant_service.py`
- Modify: `AY/routes/oauth.py:145-232` (authorize)
- Modify: `AY/routes/organizations.py:340-420, 515-612` (members POST/PATCH, invite — role validation)
- Modify: `AY/migrations/versions/009_central_iam.py`
- Test: `AY/tests/test_tenant_provisioning.py`

**Interfaces:**
- Produces: table `app_tenants(app_id FK, org_id FK, provisioned_for_user_id FK users NULL, created_at, PK(app_id, org_id), UNIQUE(app_id, provisioned_for_user_id))`. `TenantService.ensure_tenant_org(db, *, app: RegisteredApp, user: User) -> UUID` — returns the org_id the user should act in for this app: an existing active membership in any org linked via `app_tenants`, else (if `app.auto_provision_org`) creates org `name=user.display_name or email local-part`, `slug=f"ww-{user.id}"`, owner membership, `app_tenants` row, audit `org.auto_provisioned`; raises `HTTPException(403, "no organization for this application")` if neither. `TenantService.is_tenant_org(db, org_id) -> RegisteredApp | None` (first linked app with a role catalog). `WORTHWISE_ORG_ROLES = {"owner","admin","editor","viewer"}`.

- [ ] **Step 1: Write failing tests** `AY/tests/test_tenant_provisioning.py`:

```python
async def test_first_login_creates_org_and_link(test_db, app_auto, new_user):
    oid = await TenantService.ensure_tenant_org(test_db, app=app_auto, user=new_user)
    org = await test_db.get(Organization, oid); assert org.slug == f"ww-{new_user.id}"
    assert (await test_db.execute(select(UserOrganization).where(user_id==new_user.id, org_id==oid))).scalar_one().role == "owner"
    assert (await test_db.execute(select(AppTenant).where(app_id==app_auto.id, org_id==oid))).scalar_one()

async def test_second_call_is_idempotent(test_db, app_auto, new_user):
    a = await TenantService.ensure_tenant_org(...); b = await TenantService.ensure_tenant_org(...)
    assert a == b and (await count(AppTenant)) == 1

async def test_no_auto_provision_raises_403(test_db, app_manual, new_user): ...

def test_authorize_never_uses_platform_org(client, app_auto, user_token_no_org):
    r = client.get("/oauth/authorize", params={...}, headers={"Authorization": f"Bearer {user_token_no_org}"})
    code_row = ... ; assert code_row.org_id != app_auto.organization_id

def test_members_post_rejects_non_worthwise_role(client, tenant_org, owner_headers):
    assert client.post(f"/orgs/{tenant_org.id}/members", json={"user_id":..., "role":"developer"}, headers=owner_headers).status_code == 400
```

- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** `AppTenant`, `auto_provision_org`, `TenantService`. In `/oauth/authorize` token-present branch (oauth.py ~199-215) replace `org_id = org_id or app.organization_id` with `org_id = await TenantService.ensure_tenant_org(db, app=app, user=user)`. In members POST/PATCH and invite: if `await TenantService.is_tenant_org(db, org_id)` and `role not in WORTHWISE_ORG_ROLES` → 400 `"role must be one of owner, admin, editor, viewer"`. Reuse the org-creation body of `create_organization` by extracting it into `TenantService._create_org_with_owner(db, user_id, name, slug)` and calling it from both places. Append DDL to `009_central_iam.py`.
- [ ] **Step 4: Run** `pytest -v` → PASS.
- [ ] **Step 5: Commit** `feat(iam): app_tenants link and org auto-provisioning on authorize`

---

### Task 4: `switch-org` issues app-audience tokens

**Files:**
- Modify: `AY/routes/auth.py:340-371`
- Test: `AY/tests/test_switch_org.py`

**Interfaces:**
- Produces: `POST /auth/switch-org/{org_id}` accepts optional form/JSON field `client_id`. With `client_id`: validates the app exists, the user is an active member of `org_id`, and `org_id` is in `app_tenants` for that app; issues tokens via the same code path as the refresh grant (`aud=app.client_id`, resolved claims, `RefreshToken.app_id=app.id`, `expires_in=app.access_token_lifetime`). Without `client_id`: unchanged first-party behaviour.

- [ ] **Step 1: Write failing tests:**

```python
def test_switch_org_with_client_id_returns_app_audience(client, user_two_tenant_orgs, app_auto):
    body = client.post(f"/auth/switch-org/{org_b.id}", data={"client_id": app_auto.client_id}, headers=hdrs).json()
    p = jwt.get_unverified_claims(body["access_token"])
    assert p["aud"] == app_auto.client_id and p["org_id"] == str(org_b.id) and p["org_role"] == "editor"

def test_switch_org_rejects_org_not_linked_to_app(client, ...): assert r.status_code == 403
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** by extracting the refresh-branch token issuance in `oauth.py` into `async def issue_app_tokens(db, *, app, user, org_id) -> dict` (in `AY/services/token_issuance.py`) and calling it from the refresh grant, the auth-code grant, and `switch_org`. **Step 4: Run** → PASS. **Step 5: Commit** `feat(iam): switch-org can mint app-audience tokens`

---

### Task 5: App-level webhooks for membership and user lifecycle events

**Files:**
- Modify: `AY/models.py` (RegisteredApp: `webhook_url: str | None`, `webhook_secret_encrypted: Text | None`)
- Modify: `AY/services/webhook_service.py`
- Modify: `AY/routes/organizations.py` (members PATCH/DELETE, users block, org DELETE), `AY/routes/auth.py:639-712` (`DELETE /me`, deactivate)
- Modify: `AY/routes/organizations.py:708` (apps PATCH accepts `webhook_url`, `webhook_secret`)
- Modify: `AY/migrations/versions/009_central_iam.py`
- Test: `AY/tests/test_app_webhooks.py`

**Interfaces:**
- Produces: `WebhookService.fire_app_event(db, org_id: UUID, event_type: str, payload: dict) -> None` — for every `RegisteredApp` linked via `app_tenants` with a `webhook_url`, schedules `_deliver` with the decrypted secret; `_deliver` adds header `X-AuthYantra-Timestamp` (unix seconds) and signs `body` exactly as today. Event payloads: `member.removed {org_id, user_id}`, `member.role_changed {org_id, user_id, role}`, `user.blocked {user_id}`, `user.deleted {user_id}`, `org.deleted {org_id}`; `user.*` events fire for every org the user is a member of.

- [ ] **Step 1: Write failing tests** (monkeypatch `WebhookService._deliver` to capture calls):

```python
def test_member_removed_fires_to_linked_app(client, tenant_org, app_with_hook, captured):
    client.delete(f"/orgs/{tenant_org.id}/members/{u.id}", headers=owner_hdrs)
    assert captured == [("member.removed", app_with_hook.webhook_url, {"org_id": str(tenant_org.id), "user_id": str(u.id)})]

def test_unlinked_org_fires_nothing(...): assert captured == []

def test_deliver_sets_timestamp_header(respx_mock): ...  # assert "X-AuthYantra-Timestamp" in request.headers
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement**; store `webhook_secret` via `services.crypto_service.encrypt`; append columns to `009_central_iam.py`. **Step 4: Run** → PASS. **Step 5: Commit** `feat(iam): app-level lifecycle webhooks`

---

### Task 6: Console `return_to` and hosted login on the consent page

**Files:**
- Modify: `AYUI/src/pages/organizations/OrganizationDetailPage.tsx`
- Modify: `AYUI/src/pages/oauth/OAuthConsentPage.tsx`
- Modify: `AYUI/src/pages/auth/GoogleCallbackPage.tsx` (honour a pending consent URL)
- Modify: `AY/routes/organizations.py:192` (`GET /orgs/{id}` response gains `return_to_origins: list[str]` = origins of `redirect_uris` of apps linked via `app_tenants`)
- Test: `AYUI/src/pages/organizations/__tests__/returnTo.test.tsx` (vitest; add vitest + @testing-library/react to `AYUI/package.json` devDependencies if absent), `AY/tests/test_org_detail_origins.py`

**Interfaces:**
- Produces: `GET /orgs/{org_id}` includes `return_to_origins`. Console: `/organizations/:orgId?return_to=<url>` shows a "← Back to {hostname}" button linking to `return_to` only when `new URL(return_to).origin ∈ return_to_origins`; otherwise no button. Consent page: tabs **Sign in / Register** (reuse `registerSchema` and `authApi.register` from `LoginPage.tsx`, then auto-login and continue), **Continue with Google** button that stores the full consent URL in `sessionStorage["ay.pendingConsent"]` and starts the existing Google flow; `GoogleCallbackPage` redirects to that URL after tokens are stored; MFA: when `/auth/login` returns `mfa_required`, show the TOTP input and call `/auth/mfa-challenge` instead of rejecting.

- [ ] **Step 1: Failing backend test** `test_org_detail_lists_return_to_origins` asserting `["https://worthwise.marketmantra.tech"]` for an org linked to an app with `redirect_uris=["https://worthwise.marketmantra.tech/callback"]`. **Step 2:** run → FAIL. **Step 3:** implement in `get_organization`. **Step 4:** PASS, commit `feat(iam): expose return_to origins on org detail`.
- [ ] **Step 5: Failing UI test** `returnTo.test.tsx`: renders page with `?return_to=https://worthwise.marketmantra.tech/members` and mocked org detail → back button present with that href; with `?return_to=https://evil.example/` → absent. **Step 6:** run `cd AYUI && npx vitest run` → FAIL. **Step 7:** implement. **Step 8:** PASS.
- [ ] **Step 9: Consent page**: implement Register tab, Google button, MFA step as specified (no new backend endpoints needed). Manual check: `npm run build` succeeds; in a browser, the consent page offers all three paths. **Step 10: Commit** `feat(console): return_to back-link; consent page register/google/mfa`

---

### Task 7: WorthWise Alembic `0003_catchup`

**Files:**
- Create: `WW/migrations/versions/0003_catchup.py`
- Test: `WW/tests/integration/test_migrations.py`

**Interfaces:**
- Produces: revision `0003_catchup` (`down_revision="0002_add_budget_table"`) that creates, **only if absent** (use `sqlalchemy.inspect(bind).has_table` / `get_columns`), tables `category_budget`, `payee`, `rule`, `instrument`, `vault`, enum types `carryover_mode`, `rule_stage`, columns `account.opening_balance NUMERIC(20,4) NOT NULL DEFAULT 0`, `transaction.payee_id UUID NULL FK payee`, plus RLS statements from `app.db.rls.all_rls_statements()` filtered to the new tables. `downgrade()` drops only what it created (track in a local list).

- [ ] **Step 1: Failing test** (gated on `WW_TEST_DATABASE_URL`, like `test_end_to_end.py`): fresh DB → `alembic upgrade head` → inspector shows all tables above and `alembic_version == "0004_central_iam"` (Task 8 revision; assert `startswith("000")` until Task 8 lands, then pin). Second scenario: run `0001`,`0002`, then `create_all`, then `upgrade head` → succeeds (idempotent on an ahead-of-chain DB, which is production's state).
- [ ] **Step 2:** run → FAIL (no 0003). **Step 3:** implement. **Step 4:** PASS. **Step 5: Commit** `chore(db): guarded catch-up migration 0003`

---

### Task 8: WorthWise schema for central IAM

**Files:**
- Modify: `WW/app/models/household.py` (add `auth_org_id`)
- Create: `WW/app/models/audit_log.py`, `WW/app/models/token_revocation.py`
- Modify: `WW/app/models/__init__.py`, `WW/app/db/rls.py` (add `audit_log` to `HOUSEHOLD_SCOPED_TABLES` with nullable household predicate like `exchange_rate`)
- Create: `WW/migrations/versions/0004_central_iam.py`
- Test: `WW/tests/integration/test_migrations.py` (extend)

**Interfaces:**
- Produces: `Household.auth_org_id: UUID UNIQUE NOT NULL` (migration backfills existing rows with `gen_random_uuid()` placeholders and Task 13 replaces them). `AuditLog(id, household_id UUID NULL, actor_sub str, action str, method str, path str, target_org_id UUID NULL, created_at)`; `TokenRevocation(sub str, org_id UUID, not_before timestamptz, PK(sub, org_id))`. Revision `0004_central_iam`, `down_revision="0003_catchup"`.

- [ ] **Step 1:** extend migration test: after `upgrade head`, `household.auth_org_id` exists NOT NULL UNIQUE; `audit_log`, `token_revocation` exist. **Step 2:** FAIL. **Step 3:** implement models + migration + GRANTs for `ww_app` inside the migration (`GRANT SELECT, INSERT, UPDATE, DELETE ON audit_log, token_revocation TO ww_app` guarded by `DO $$ IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='ww_app')`). **Step 4:** PASS. **Step 5: Commit** `feat(db): auth_org_id, audit_log, token_revocation`

---

### Task 9: WorthWise token verification hardening and config

**Files:**
- Modify: `WW/app/core/security.py:27-50, 80-122`
- Modify: `WW/app/core/config.py` (add `dev_auth_bypass: bool = False`, `authyantra_base_url: str`, `authyantra_webhook_secret: str = ""`; change `dev_auth_enabled`)
- Modify: `WW/app/main.py` (startup assert)
- Modify: `WW/backend/.env.example`
- Test: `WW/tests/test_security_claims.py`

**Interfaces:**
- Produces: `TokenClaims` gains `org_id: uuid.UUID | None`, `org_role: str | None`, `permissions: frozenset[str]`, `product_admin: bool`, `iat: int`. `verify_access_token` raises `TokenError("not an access token")` unless `payload.get("type") == "access"`. `settings.dev_auth_enabled` is `env in {development,dev,test,testing} and dev_auth_bypass`. `create_app()` raises `RuntimeError` if `settings.is_production and settings.dev_auth_bypass`.

- [ ] **Step 1: Failing tests** (pure; build tokens with a test RSA key and monkeypatch `_jwks_cache.get`):

```python
def test_rejects_token_without_type(): with pytest.raises(TokenError): verify_access_token(sign({..., "aud": AUD, "iss": ISS}))  # no type
def test_rejects_refresh_type(): ... "type": "refresh" ...
def test_parses_org_claims(): c = verify_access_token(sign({..."type":"access","org_id":str(oid),"org_role":"editor","permissions":["report.view"],"product_admin":False}))
    assert c.org_id == oid and c.org_role == "editor" and "report.view" in c.permissions and c.product_admin is False
def test_dev_bypass_requires_flag(monkeypatch): settings with env=development, dev_auth_bypass=False → verify_access_token("dev:x") raises TokenError
def test_production_refuses_bypass(): create_app() raises RuntimeError when is_production and dev_auth_bypass
```

- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS (`pytest tests/test_security_claims.py tests/test_ledger.py -v`). **Step 5: Commit** `fix(auth): enforce access token type, parse org claims, explicit dev bypass`

---

### Task 10: WorthWise request context derived from the token

**Files:**
- Modify: `WW/app/api/deps.py:76-123` (`get_context`, `_resolve_household_id`), `:57-73` (`has_permission`, `can_view_shadow`)
- Modify: `WW/app/services/provisioning.py:66-124` (`create_household` gains `auth_org_id`, `base_currency="INR"` default; stop seeding `DEFAULT_ROLES`; stop creating `Role` rows), `WW/app/db/seed.py` (delete `DEFAULT_ROLES`)
- Modify: `WW/app/api/v1/households.py` (`POST /households` → 410 Gone; `GET` lists households the user is a member of, unchanged)
- Modify: `WW/app/models/household.py` (`HouseholdMember.org_role: str` nullable; keep `role_id` nullable for migration safety)
- Test: `WW/tests/integration/test_context_from_token.py`, `WW/tests/test_context_pure.py`

**Interfaces:**
- Consumes: `TokenClaims` from Task 9; `AuditLog`, `TokenRevocation` from Task 8.
- Produces: `get_context` algorithm: (1) `claims = get_claims()`; (2) `target_org = X-Act-As-Org header if claims.product_admin else claims.org_id`; 400 if `claims.org_id is None and not product_admin`; (3) if `TokenRevocation(sub, target_org).not_before > claims.iat` → 401 `"token revoked"`; (4) `household = by auth_org_id`; if none and `target_org == claims.org_id` → `create_household(session, owner=user, name=claims.name or email, base_currency="INR", auth_org_id=target_org)`; (5) `set_rls_context`; (6) upsert `HouseholdMember(household, user, org_role=claims.org_role, status=active)` when `claims.org_role` is not None; if `claims.org_role is None and not product_admin` → 403; (7) `RequestContext.permissions = claims.permissions` and `has_permission` reads that set; product admin acting-as has all permissions; (8) when acting-as, insert `AuditLog(actor_sub, action="act_as", method, path, target_org_id)`. `can_view_shadow` keeps using `member.can_view_shadow`/`project_access` (unchanged semantics); `member_project_access` is now **empty by default** for new members (no auto-grant).

- [ ] **Step 1: Failing pure tests** `test_context_pure.py`: `has_permission` uses `claims.permissions`; `product_admin` acting-as → `has_permission(anything) is True`.
- [ ] **Step 2: Failing integration tests** `test_context_from_token.py` (gated): first request with a new `org_id` creates a household with `auth_org_id` and `base_currency=="INR"` and an owner `household_member`; **removed member** (membership row deleted, valid token) → `GET /projects` returns 403 (*Review Focus 1*); **revocation**: insert `TokenRevocation(not_before = iat+1)` → 401; `not_before == iat` → not revoked (*Review Focus 5*); **concurrency**: `asyncio.gather` two first requests for the same `org_id` → one household (*Review Focus 2*; relies on `auth_org_id UNIQUE` + catching `IntegrityError` and re-selecting); `X-Household-Id` header is ignored; product admin with `X-Act-As-Org` on a foreign org → 200 and one `audit_log` row.
- [ ] **Step 3:** FAIL. **Step 4:** implement. **Step 5:** PASS; run full `pytest`. **Step 6: Commit** `feat(auth): derive tenant and permissions from authYantra token; product-admin act-as with audit`

---

### Task 11: WorthWise Members API (roster proxy + project/shadow grants)

**Files:**
- Create: `WW/app/api/v1/members.py`, `WW/app/schemas/member.py`, `WW/app/services/authyantra_client.py`
- Modify: `WW/app/api/v1/router.py`
- Test: `WW/tests/test_members_api.py` (httpx `MockTransport` for the authYantra call), `WW/tests/integration/test_member_access.py`

**Interfaces:**
- Produces: `AuthYantraClient(base_url).list_org_members(org_id, bearer: str) -> list[dict]` (forwards the caller's own bearer to `GET {base}/orgs/{org_id}/members`). `GET /members` (permission `member.manage`) → `[{sub, email, display_name, org_role, can_view_shadow, project_access: [{project_id, access_level, can_view_shadow}] , manage_url}]` where `manage_url = f"{authyantra_console_url}/organizations/{auth_org_id}?return_to={quote(frontend_members_url)}"`. `PATCH /members/{sub}/access` body `{"can_view_shadow": bool | None, "project_access": [{"project_id": UUID, "access_level": "none|viewer|editor|manager", "can_view_shadow": bool | None}] | None}` (permission `member.manage`; cannot target yourself; 404 if `sub` has no membership row).

- [ ] **Step 1: Failing tests**: roster merges authYantra members with local grants and includes `manage_url` with encoded `return_to`; `PATCH` for a non-member `sub` → 404; `PATCH` self → 400; granting `project_access` then `GET /projects` as that member returns only granted projects (integration).
- [ ] **Step 2:** FAIL. **Step 3:** implement; add `settings.authyantra_console_url`, `settings.frontend_base_url`. **Step 4:** PASS. **Step 5: Commit** `feat(members): roster proxy and project/shadow grants`

---

### Task 12: WorthWise webhook receiver

**Files:**
- Create: `WW/app/api/webhooks.py` (mounted at `/webhooks/authyantra`, outside `/api/v1`, no bearer auth)
- Modify: `WW/app/main.py`
- Test: `WW/tests/test_webhook_receiver.py`

**Interfaces:**
- Consumes: Task 5 payloads/headers; `settings.authyantra_webhook_secret`.
- Produces: `POST /webhooks/authyantra`: verify `X-AuthYantra-Timestamp` within 300 s, verify `X-AuthYantra-Signature-256` with `hmac.compare_digest`; on `member.removed`/`user.blocked`/`user.deleted`: delete `household_member` rows for `(sub, org)` (all orgs for `user.*`), upsert `TokenRevocation(sub, org_id, not_before=now)`; on `member.role_changed`: upsert `TokenRevocation` (forces re-login/refresh so claims refresh); on `org.deleted`: mark household inactive (add `Household.is_active: bool default True` in this task's small migration `0005_household_is_active`). Returns 204. Runs as the schema-owning session (bypasses RLS) since there is no user context.

- [ ] **Step 1: Failing tests**: valid signed `member.removed` → 204, member row gone, revocation row present; tampered body → 401 and no change; timestamp 400 s old → 401 (*Review Focus 3*); unknown event → 204 no-op.
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS. **Step 5: Commit** `feat(webhooks): authYantra lifecycle receiver with HMAC + replay guard`

---

### Task 13: Backfill existing tenants (one-off scripts, both repos)

**Files:**
- Create: `AY/scripts/backfill_worthwise_tenants.py` (input: JSON list `[{owner_email, household_id}]` → creates org `ww-<user_id>` + owner membership + `app_tenants`; prints `{household_id: org_id}`), run on the VPS with the production venv
- Create: `WW/scripts/backfill_auth_org_ids.py` (input: that JSON map → `UPDATE household SET auth_org_id = …`)
- Test: `AY/tests/test_backfill_script.py` (function-level: given a user and app, creates org/link idempotently)

- [ ] **Step 1:** failing test; **Step 2:** FAIL; **Step 3:** implement both scripts as importable functions with `if __name__ == "__main__"` CLIs; **Step 4:** PASS; **Step 5: Commit** both repos `chore(iam): tenant backfill scripts`

---

### Task 14: WorthWise SPA — revoke on sign-out, org switcher, Members page

**Files:**
- Modify: `WWUI/src/lib/auth.ts:104-130` (`signOut` → `revokeAndSignOut`), add `switchOrg(orgId)`
- Modify: `WWUI/src/lib/api.ts` (remove `X-Household-Id` interceptor; add `listMembers`, `updateMemberAccess`, `listMyOrgs`)
- Modify: `WWUI/src/lib/store.ts` (drop `householdId`; add `orgId` derived from the token's `org_id` claim)
- Modify: `WWUI/src/App.tsx` (HouseholdBar → OrgSwitcher using `/auth/my-orgs` + `switch-org`; add **Members** tab)
- Create: `WWUI/src/components/Members.tsx`
- Modify: `WWUI/.env.development`, `.env.production` (add `VITE_AUTHYANTRA_CONSOLE_URL`)
- Test: `WWUI/src/lib/__tests__/auth.test.ts` (vitest + msw or fetch mock; add to devDependencies)

**Interfaces:**
- Consumes: Task 4 `switch-org` with `client_id`; Task 11 `/members`; authYantra `/oauth/revoke`, `/auth/my-orgs`.
- Produces: `revokeAndSignOut(): Promise<void>` posts `token=<refresh>&token_type_hint=refresh_token&client_id=…` to `${ISSUER}/oauth/revoke` (ignore failures), then clears state. `switchOrg(orgId: string): Promise<void>` calls `POST ${ISSUER}/auth/switch-org/{orgId}` with `client_id`, stores both tokens, invalidates all queries (`queryClient.clear()`). Members page: table from `GET /members` with per-member project checkboxes (`access_level` `viewer` when checked, `none` when unchecked), a shadow toggle, and the "Manage members & roles in authYantra →" link using `manage_url`.

- [ ] **Step 1: Failing tests**: `revokeAndSignOut` issues one POST to `/oauth/revoke` with the stored refresh token then clears `localStorage`; `switchOrg` stores returned tokens; `api` request has **no** `X-Household-Id` header.
- [ ] **Step 2:** `npx vitest run` → FAIL. **Step 3:** implement. **Step 4:** PASS; `npm run build` succeeds. **Step 5: Commit** `feat(ui): revoke on sign-out, org switcher, members page with authYantra link`

---

### Task 15: Production rollout runbook and acceptance

**Files:**
- Create: `wothWise/docs/superpowers/plans/2026-10-17-authyantra-central-iam-rollout.md`

- [ ] **Step 1:** Write the runbook, in order: (a) authYantra: `scp` changed files; `alembic upgrade head` (009); set `.env` `WORTHWISE_CLIENT_ID`; run `seed_worthwise_role_catalog.py`; set `auto_provision_org=true`, `webhook_url=https://worthwise.marketmantra.tech/webhooks/authyantra`, `webhook_secret` on the WorthWise app via `PATCH /orgs/{platform}/apps/{id}`; run `backfill_worthwise_tenants.py` with the owner's email/household; restart `authyantra-api`. (b) WorthWise: `scp`; `alembic upgrade head` (0003→0005) as the `worthwise` role; run `backfill_auth_org_ids.py`; `.env`: `WW_DEV_AUTH_BYPASS=false`, `WW_AUTHYANTRA_BASE_URL`, `WW_AUTHYANTRA_CONSOLE_URL`, `WW_AUTHYANTRA_WEBHOOK_SECRET`, `WW_FRONTEND_BASE_URL`; restart `worthwise-api`; build + copy SPA. (c) Rebuild + copy authYantra UI (`VITE_API_URL=` empty). (d) Smoke: spec §6 items 1–7 as a checklist with the exact curl/browser step for each.
- [ ] **Step 2:** Execute the runbook (requires the user's go-ahead for each production step, as throughout this session). Record outcomes against §6 in the runbook.
- [ ] **Step 3: Commit** `docs: central IAM rollout runbook with acceptance results`

---

## Self-review notes

- Spec coverage: §4.1 (T3, T10), §4.2 (T2, T9, T10), §4.3 (T11, T14), §4.4 (T6, T14), §4.5 (T3, T5, T12), §4.6 items 1–8 (T9, T1, T14, T1, T1, T9, T1/T9, T8+T10), §4.7 (T7, T8, T13, T15), §4.8 left to the builder per spec §5 (seed-local) — add as a sub-step of T15 if time allows; §6 acceptance (T15).
- Types: `TokenClaims.permissions: frozenset[str]` (T9) is what `RequestContext.permissions` holds (T10) and what `has_permission` reads; `org_role` string vocabulary is shared by T2/T3/T10/T11; `AppTenant` is used by T3/T5/T6/T13.
- Proportion: bodies are given only for the `get_context` algorithm (T10) because its ordering is the security-critical decision the signature does not determine.
