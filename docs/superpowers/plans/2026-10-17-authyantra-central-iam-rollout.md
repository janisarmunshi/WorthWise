# authYantra central IAM: production rollout runbook

Status: DRAFT, not yet executed. Every production step needs the user's explicit go-ahead.
Spec: `docs/superpowers/specs/2026-10-17-authyantra-central-iam-design.md` (section 6 = acceptance).
Branch: `feat/central-iam` in both repos (wothWise, authYantra).

Items marked **VERIFY ON SERVER** could not be confirmed from the repos; check them before relying on them.

## 0. Facts and conventions

- One VPS `200.97.160.153` (srv1806880). `ssh -i ~/.ssh/worthwise_deploy worker@200.97.160.153`.
  `worker` needs the **sudo password** for `systemctl`, `nginx`, `psql`. Never paste it into this file or any script.
- No Docker. systemd + venvs. Neither `/opt` dir is a git clone; deploys are `scp` then `systemctl restart`.

| Service | Dir | Listen | Notes |
|---|---|---|---|
| `authyantra-api` | `/opt/authyantra/auth-service` (venv `venv/`) | 127.0.0.1:8000 | serves console from `static/` |
| `worthwise-api` | `/opt/worthwise/backend` (venv `venv/`) | 127.0.0.1:8001 | API prefix `/api/v1`, `/health`, `/webhooks/authyantra` |

- nginx: `/etc/nginx/sites-available/worthwise-marketmantra-tech` (SPA from `/var/www/worthwise`, `/api/` -> 8001) and `auth-marketmantra-tech` (`/` -> 8000). Domains are `.tech` only.
- DBs: WW `worthwise` (app role `ww_app`, RLS enforced; schema owner `worthwise`; superuser via `sudo -u postgres psql`). AY `authyantra_prod`.
- WW OAuth client id: `client_aHGnlanlnPqoWo1exjQlXA` (public PKCE client).
- Generate secrets with `python3 -c "import secrets;print(secrets.token_urlsafe(32))"`; keep them only in the `.env` files and a password manager.
- Placeholders: `<TS>` (backup timestamp), `<WEBHOOK_SECRET>`, `<WW_SYSTEM_PASSWORD>`, `<WW_OWNER_PASSWORD>` (password of DB role `worthwise`, from the existing server `.env`/password manager), `<AY_APP_ID>`, `<AY_PLATFORM_ORG_ID>`, `<ADMIN_TOKEN>`.
- On the VPS, once per session: `export TS=$(date +%Y%m%d-%H%M%S)` (use the same TS for the whole rollout; write it down).
- On your workstation (git-bash) for the scp steps:
  ```bash
  export VPS=worker@200.97.160.153
  export SSHK="-i $HOME/.ssh/worthwise_deploy"
  ```

## 1. Pre-flight (nothing changes yet)

1. Final whole-branch code review is done and both branches are the release candidate (ledger R30).
2. Backups on the VPS (timestamped with `$TS`):
   ```bash
   # authYantra: files that will change
   mkdir -p /opt/authyantra/backup-$TS
   cd /opt/authyantra/auth-service
   cp -a main.py models.py schemas.py config.py routes services migrations scripts static .env /opt/authyantra/backup-$TS/
   # WorthWise: app/, migrations, scripts, project files, env, and the deployed SPA
   mkdir -p /opt/worthwise/backup-$TS
   cd /opt/worthwise/backend
   cp -a app migrations scripts pyproject.toml alembic.ini .env /opt/worthwise/backup-$TS/
   cp -a /var/www/worthwise /opt/worthwise/backup-$TS/www
   chmod 600 /opt/authyantra/backup-$TS/.env /opt/worthwise/backup-$TS/.env
   # DB dumps (needed to roll back migrations that cannot be downgraded)
   sudo -u postgres pg_dump -Fc worthwise       > /tmp/worthwise-$TS.dump
   sudo -u postgres pg_dump -Fc authyantra_prod > /tmp/authyantra_prod-$TS.dump
   ls -l /tmp/*-$TS.dump
   ```
   Verify: both dumps non-empty; both backup dirs populated. (VERIFY ON SERVER: every path above exists; `cp` fails loudly if not. `/var/www/worthwise` may need `sudo cp`.)
3. Record current Alembic state:
   ```bash
   cd /opt/authyantra/auth-service && venv/bin/alembic current
   cd /opt/worthwise/backend       && venv/bin/alembic current
   ```
   Expected WW: `0002_add_budget_table` (stamp is behind the real schema; `0003_catchup` reconciles). Expected AY: its pre-release head (`008_phases1_to_4_enhancements` per the repo).

   **If AY prints nothing (unstamped), do NOT run `upgrade head` blindly.** 009 adds columns/tables to a schema that must already be at 008:
   - `sudo -u postgres psql authyantra_prod -c "select to_regclass('public.alembic_version')"` and `-c "\d registered_apps"`.
   - If `registered_apps` exists with its 008 columns (e.g. `logo_url`) and `app_tenants` does NOT exist, the schema is at 008: run `venv/bin/alembic stamp 008_phases1_to_4_enhancements` (confirm the id with `ls migrations/versions`), then `alembic current` must show it.
   - If `app_tenants` already exists, 009 was applied by hand: stamp `009_central_iam` instead and skip the upgrade.
   - If the schema is older than 008 or you cannot tell, stop and ask the user.
4. Health baseline, all must be 200:
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" https://auth.marketmantra.tech/health
   curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8001/health        # on the VPS
   curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/
   ```
5. Capture "before" evidence for acceptance item 7 (on the VPS):
   ```bash
   sudo -u postgres psql -d worthwise -c "select (select count(*) from household) h, (select count(*) from account) a, (select count(*) from transaction) t;"
   ```
   (VERIFY ON SERVER: table names `account`, `transaction`.) Save the numbers.
6. **Issuer check (gate).** authYantra's `ISSUER` must equal WorthWise's `WW_OIDC_ISSUER` exactly (scheme, host, no trailing slash); otherwise every WorthWise request fails `iss` verification after cutover:
   ```bash
   grep -E '^ISSUER=' /opt/authyantra/auth-service/.env
   grep -E '^WW_OIDC_ISSUER=' /opt/worthwise/backend/.env || echo "WW_OIDC_ISSUER unset -> code default https://auth.marketmantra.tech"
   curl -s https://auth.marketmantra.tech/.well-known/openid-configuration | python3 -c "import sys,json;print(json.load(sys.stdin)['issuer'])"
   ```
   Verify: all three print `https://auth.marketmantra.tech`. If `ISSUER` is missing from the AY `.env`, add `ISSUER=https://auth.marketmantra.tech` in Phase A step A4 (the code default is `http://localhost:8000`). Stop on any mismatch.

## 2. Phase A: authYantra (one ordered list; do the steps in exactly this order)

Order: A1 code + console in place -> A2 install + migrate 009 -> A3 seed catalog -> A4 set `.env` (incl. `PLATFORM_ORG_ID`) -> A5 restart authYantra -> A6 app webhook PATCH + `auto_provision_org` SQL -> A7 backfill (Phase B). The old process keeps serving the old code until A5; 009 is additive, so A2 is safe under it.

**A1. Copy code and the console build** (from the authYantra checkout on `feat/central-iam`; never copy `.env`, `venv`, `__pycache__`, `tests`). `config.py` **changed** on this branch (new `PLATFORM_ORG_ID` setting), so it is copied too:
   ```bash
   cd authYantra/auth-service
   scp $SSHK main.py models.py schemas.py config.py requirements.txt $VPS:/opt/authyantra/auth-service/
   scp $SSHK -r routes services migrations scripts $VPS:/opt/authyantra/auth-service/
   ```
   Console UI. **`VITE_API_URL` MUST be empty** (the local `.env` has `http://localhost:8000`, which breaks production login):
   ```bash
   cd authYantra/ui
   npm ci
   VITE_API_URL= npm run build          # outDir = ../auth-service/static
   grep -rl "localhost:8000" ../auth-service/static && echo "STOP: localhost baked in"
   scp $SSHK -r ../auth-service/static $VPS:/opt/authyantra/auth-service/static.new
   ```
   PowerShell: `$env:VITE_API_URL=""; npm run build`. Verify: no "STOP" line. On the VPS swap it in (served from disk, so it goes live now; until A5 the new console talks to the old API):
   ```bash
   cd /opt/authyantra/auth-service && mv static static.old-$TS && mv static.new static
   ```

**A2. Install dependencies and migrate 009** (on the VPS):
   ```bash
   cd /opt/authyantra/auth-service
   venv/bin/pip install -r requirements.txt
   venv/bin/python -c "import main; print('import ok')"
   venv/bin/alembic upgrade head
   venv/bin/alembic current
   ```
   Verify: `import ok`; `009_central_iam (head)`. (If `alembic current` was empty in pre-flight, follow the stamp procedure in section 1 step 3 first.)

**A3. Seed the role catalog.** MUST happen before any member is added to a WorthWise org (role validation depends on it):
   ```bash
   cd /opt/authyantra/auth-service
   venv/bin/python scripts/seed_worthwise_role_catalog.py --client-id client_aHGnlanlnPqoWo1exjQlXA
   ```
   Idempotent. Verify: `sudo -u postgres psql authyantra_prod -c "select role, count(*) from app_role_permissions group by 1"` lists owner, admin, editor, viewer.

**A4. Set the authYantra `.env`** (`/opt/authyantra/auth-service/.env`). First look up the ids:
   ```bash
   # the WorthWise app and the platform org that owns it
   sudo -u postgres psql authyantra_prod -c "select id, organization_id, auto_provision_org, webhook_url from registered_apps where client_id='client_aHGnlanlnPqoWo1exjQlXA'"
   # which orgs hold a super_user role, and who has it
   sudo -u postgres psql authyantra_prod -c "select o.id as org_id, o.name, u.email from roles r join organizations o on o.id = r.organization_id join user_roles ur on ur.role_id = r.id join users u on u.id = ur.user_id where r.name = 'super_user' order by o.name, u.email"
   ```
   `registered_apps.id` = `<AY_APP_ID>`, `registered_apps.organization_id` = `<AY_PLATFORM_ORG_ID>`. The platform admin's row in the second query must show the **same** org id. If the platform admin's `super_user` role is in a different org, stop and ask the user which org is the platform org. A `super_user` role in any other org is now inert (only `PLATFORM_ORG_ID` counts, ledger R31); list those orgs for the user, since tenants created them themselves.

   Add these lines (placeholders shown; type real values only on the server):
   ```
   AUTHYANTRA_WORTHWISE_CLIENT_ID=client_aHGnlanlnPqoWo1exjQlXA
   PLATFORM_ORG_ID=<AY_PLATFORM_ORG_ID>
   ```
   Also confirm `ISSUER=https://auth.marketmantra.tech` is present (pre-flight step 6). **Without `PLATFORM_ORG_ID` nobody is a super user after A5**: console cross-org admin and WorthWise `product_admin` go dark, and the service logs the warning `PLATFORM_ORG_ID is not set` once. `AUTHYANTRA_WORTHWISE_CLIENT_ID` is read by the scripts from the process environment (they also accept `--client-id`, which the commands here pass). (VERIFY ON SERVER: the service picks up `.env` via pydantic's `env_file` in its working dir or via systemd `EnvironmentFile=`; A5 verifies `PLATFORM_ORG_ID` arrived.)

**A5. Restart authYantra and check:**
   ```bash
   sudo systemctl restart authyantra-api && sleep 2 && systemctl is-active authyantra-api
   curl -s https://auth.marketmantra.tech/health
   sudo journalctl -u authyantra-api -n 40 --no-pager
   ```
   Verify: `active`, health 200, no tracebacks. Log into the console as the platform admin and open another org's members page; then `journalctl` must **not** show `PLATFORM_ORG_ID is not set` (smoke 6.8 re-checks).

**A6. Configure the WorthWise RegisteredApp** (needs the new code from A5). Generate the shared secret once and keep it for Phase C:
   ```bash
   python3 -c "import secrets;print(secrets.token_urlsafe(32))"      # -> <WEBHOOK_SECRET>
   ```
   Webhook url + secret via the API (the secret is stored Fernet-encrypted with `ENCRYPTION_KEY`, so never set it with raw SQL). Get `<ADMIN_TOKEN>` by logging into the console as the platform admin and copying the access token from DevTools, or
   `curl -s -X POST https://auth.marketmantra.tech/auth/login -H 'content-type: application/json' -d '{"email":"<ADMIN_EMAIL>","password":"<ADMIN_PASSWORD>"}'` (use `/auth/mfa-challenge` if MFA is on). Then:
   ```bash
   curl -s -X PATCH https://auth.marketmantra.tech/orgs/<AY_PLATFORM_ORG_ID>/apps/<AY_APP_ID> \
     -H "Authorization: Bearer <ADMIN_TOKEN>" -H 'content-type: application/json' \
     -d '{"webhook_url":"https://worthwise.marketmantra.tech/webhooks/authyantra","webhook_secret":"<WEBHOOK_SECRET>"}'
   ```
   `auto_provision_org` cannot be set via PATCH (`RegisteredAppUpdate` has no such field); set it with SQL:
   ```bash
   sudo -u postgres psql authyantra_prod -c "update registered_apps set auto_provision_org=true where id='<AY_APP_ID>'"
   ```
   Verify: `sudo -u postgres psql authyantra_prod -c "select auto_provision_org, webhook_url, webhook_secret_encrypted is not null from registered_apps where id='<AY_APP_ID>'"` -> `t | https://worthwise.marketmantra.tech/webhooks/authyantra | t`.

**A7. Backfill: run Phase B now** (it uses the AY venv and DB). WorthWise is untouched so far.

## 3. Phase B: tenants and backfill (Phase A step A7; BEFORE new WorthWise code serves traffic)

Why (ledger Task 10): if the new WW code goes live before `household.auth_org_id` holds real org ids, the owner's first login auto-creates a duplicate household under the real org id.

1. Produce the input JSON from the WW DB on the VPS (works before the WW migration, it does not use `auth_org_id`; `postgres` is superuser so RLS does not hide rows):
   ```bash
   sudo -u postgres psql -d worthwise -At -c "select coalesce(json_agg(json_build_object('owner_email', u.email, 'household_id', h.id::text, 'household_name', h.name) order by h.id), '[]'::json) from household h join app_user u on u.id = h.owner_user_id where u.email is not null;" > /tmp/households.json
   cat /tmp/households.json
   ```
   Verify: one entry per household (compare with `select count(*) from household`), emails belong to real authYantra users. (VERIFY ON SERVER: `app_user.email` is populated for the owner; if it is NULL, supply the owner's authYantra email by hand in the JSON.)
2. Run the AY backfill; stdout is the map, stderr diagnostics:
   ```bash
   cd /opt/authyantra/auth-service
   venv/bin/python scripts/backfill_worthwise_tenants.py /tmp/households.json \
       --client-id client_aHGnlanlnPqoWo1exjQlXA > /tmp/org_map.json
   echo "exit=$?"; cat /tmp/org_map.json        # {household_id: org_id}
   ```
   Verify: exit 0 (1 = some entry failed; fix and re-run, it is idempotent), map has one org per household, and the org appears in the console under the owner. `/tmp/org_map.json` stays on the VPS for Phase C step 6.

## 4. Phase C: WorthWise database and code

1. Create the system role (SELECT only; BYPASSRLS). Generate `<WW_SYSTEM_PASSWORD>` with the secrets one-liner. Prefer entering the password interactively so it does not land in shell history:
   ```bash
   sudo -u postgres psql -d worthwise
   ```
   then at the `psql` prompt:
   ```sql
   CREATE ROLE ww_system LOGIN NOSUPERUSER BYPASSRLS;
   \password ww_system
   GRANT CONNECT ON DATABASE worthwise TO ww_system;
   GRANT USAGE ON SCHEMA public TO ww_system;
   GRANT SELECT ON household, household_member, app_user TO ww_system;
   ```
   `ww_system` is **read-only by design** (ledger R17/R24): the system session only looks up `household` by `auth_org_id` (and reads owner/member info); every write goes through the normal `ww_app` RLS session. Do not grant INSERT/UPDATE/DELETE. Grant SELECT on more tables only if the app logs a `permission denied` for a table.
   Verify: `sudo -u postgres psql -d worthwise -c "select rolname, rolbypassrls, rolsuper from pg_roles where rolname in ('ww_system','ww_app')"` -> `ww_system | t | f` and `ww_app | f | f`.
2. **Stop WorthWise (MANDATORY; downtime starts here):**
   ```bash
   sudo systemctl stop worthwise-api; systemctl is-active worthwise-api   # expect: inactive
   ```
   Not optional: migration 0004 makes `household.auth_org_id` NOT NULL and the old code creates households without it, so a signup served by the old process after step 4 answers 500. It stays stopped until step 8 (started only after the new code, migrations, backfill and `.env` are all in place).
   Then copy the WW code (from the wothWise checkout on `feat/central-iam`):
   ```bash
   cd wothWise/backend
   scp $SSHK -r app migrations scripts $VPS:/opt/worthwise/backend/
   scp $SSHK pyproject.toml alembic.ini $VPS:/opt/worthwise/backend/
   ```
3. Install dependencies and verify the import **BEFORE starting** (the prod venv was once missing `python-multipart`):
   ```bash
   cd /opt/worthwise/backend
   venv/bin/pip install -e .          # or: venv/bin/pip install -r requirements.txt
   venv/bin/pip show python-multipart | head -2
   venv/bin/python -c "import app.main; print('import ok')"
   ```
   Verify: `import ok`. If it raises, install the missing module and retry. Do not restart until this passes.
4. Migrate as the schema owner `worthwise` (not `ww_app`, which cannot create tables/policies). Precondition: `systemctl is-active worthwise-api` prints `inactive` (step 2):
   ```bash
   cd /opt/worthwise/backend
   export WW_DATABASE_URL_SYNC='postgresql+psycopg://worthwise:<WW_OWNER_PASSWORD>@localhost:5432/worthwise'
   venv/bin/alembic current            # 0002_add_budget_table
   venv/bin/alembic upgrade head       # 0003_catchup -> 0004_central_iam -> 0005_member_org_role -> 0006_household_is_active
   venv/bin/alembic current            # expect 0006_household_is_active (head)
   unset WW_DATABASE_URL_SYNC
   ```
   (Type the real password only in that terminal; history-safe: start the line with a space if `HISTCONTROL=ignorespace`.)
   Verify: head is `0006_household_is_active`; `sudo -u postgres psql -d worthwise -c "\d household" | grep -E "auth_org_id|is_active"`; `\dt` lists `audit_log` and `token_revocation`.
5. Grants after migration: confirm `ww_app` can use the new tables (migration 0004 grants it; ledger Task 8): `sudo -u postgres psql -d worthwise -c "select has_table_privilege('ww_app','audit_log','INSERT'), has_table_privilege('ww_app','token_revocation','INSERT')"` -> `t | t`. Re-run the `ww_system` GRANT SELECT from step 1 if you added tables.
6. Run the WW backfill with the map from Phase B (it needs the `ww_system` URL for read-only lookups; `WW_DATABASE_URL` (ww_app) comes from the existing `.env`):
   ```bash
   cd /opt/worthwise/backend
   WW_SYSTEM_DATABASE_URL='postgresql+asyncpg://ww_system:<WW_SYSTEM_PASSWORD>@localhost:5432/worthwise' \
     venv/bin/python -m scripts.backfill_auth_org_ids /tmp/org_map.json
   echo "exit=$?"
   sudo -u postgres psql -d worthwise -c "select id, name, auth_org_id from household"
   ```
   Verify: exit 0; every household has a real `auth_org_id` matching the map. **Do not proceed if any household is unmapped.**
7. WW `.env` (`/opt/worthwise/backend/.env`): set exactly these (keep existing `WW_DATABASE_URL`, `WW_MASTER_KEY`, `WW_ENV`):
   ```
   WW_DEV_AUTH_BYPASS=false
   WW_SYSTEM_DATABASE_URL=postgresql+asyncpg://ww_system:<WW_SYSTEM_PASSWORD>@localhost:5432/worthwise
   WW_AUTHYANTRA_BASE_URL=https://auth.marketmantra.tech
   WW_AUTHYANTRA_CONSOLE_URL=https://auth.marketmantra.tech
   WW_AUTHYANTRA_WEBHOOK_SECRET=<WEBHOOK_SECRET>
   WW_FRONTEND_BASE_URL=https://worthwise.marketmantra.tech
   ```
   `<WEBHOOK_SECRET>` must equal the value stored on the authYantra app in Phase A step A6. `chmod 600 .env`. Re-check: `venv/bin/python -c "import app.main; print('import ok')"`.
8. Start WorthWise (downtime ends):
   ```bash
   sudo systemctl start worthwise-api && sleep 2 && systemctl is-active worthwise-api
   curl -s http://127.0.0.1:8001/health
   sudo journalctl -u worthwise-api -n 40 --no-pager
   ```
   Verify: `active`, health 200, no tracebacks, no `permission denied`.
9. Build and ship the SPA:
   ```bash
   cd wothWise/frontend
   npm ci
   export VITE_OIDC_ISSUER=https://auth.marketmantra.tech
   export VITE_OIDC_CLIENT_ID=client_aHGnlanlnPqoWo1exjQlXA
   export VITE_OIDC_REDIRECT_URI=https://worthwise.marketmantra.tech/callback
   export VITE_AUTHYANTRA_CONSOLE_URL=https://auth.marketmantra.tech
   npm run build
   scp $SSHK -r dist $VPS:/tmp/ww-dist-$TS
   ```
   then on the VPS: `sudo rsync -a --delete /tmp/ww-dist-$TS/ /var/www/worthwise/` (the pre-flight SPA backup covers a bad copy). (VERIFY ON SERVER: the redirect path `/callback` and the env var names match the deployed build; they come from `frontend/src/lib/auth.ts` and `.env.development`.)
   Verify: `curl -s https://worthwise.marketmantra.tech/ | grep -o 'assets/[^"]*\.js' | head -1` shows the new bundle; `grep -rl "localhost" /var/www/worthwise` prints nothing.

## 5. Phase D: nginx webhook route

Back up, then edit (sudo) `/etc/nginx/sites-available/worthwise-marketmantra-tech`. Inside the HTTPS `server {}` block, next to `location /api/`:

```nginx
    location /webhooks/ {
        proxy_pass http://127.0.0.1:8001/webhooks/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        client_max_body_size 1m;
    }
```
```bash
sudo cp /etc/nginx/sites-available/worthwise-marketmantra-tech /etc/nginx/sites-available/worthwise-marketmantra-tech.bak-$TS
sudo nginx -t && sudo systemctl reload nginx
```
Verify: `nginx -t` OK; an unsigned POST is answered by the app, not by the SPA/404:
`curl -s -o /dev/null -w "%{http_code}\n" -X POST https://worthwise.marketmantra.tech/webhooks/authyantra -d '{}'` -> `401` (app JSON error). HTML or 404 means the location is not matching (the SPA `try_files` catch-all must come after it).

## 6. Smoke test (spec section 6 acceptance)

Use a private browser window for browser steps. Tokens for curl come from DevTools (Network: the `POST /oauth/token` response). Placeholders: `<ACCESS>`, `<REFRESH>`, `<ID_TOKEN>`. Write the outcome and date on each "Result" line. Optional: tail `sudo journalctl -fu authyantra-api` and `-fu worthwise-api`.

### 6.1 New user gets an organization automatically
- Browser: open `https://worthwise.marketmantra.tech`, sign in, on the authYantra consent page choose Register with a fresh email, accept.
- Expected: land in WorthWise inside an organization, no manual household step. In the console `https://auth.marketmantra.tech` as platform admin the new user's org (`ww-<user_id>`) exists and is linked to the WorthWise app.
- `curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/api/v1/me -H "Authorization: Bearer <ACCESS>"` -> `200`.
- Result: ____

### 6.2 Owner invites an editor; no projects until granted; shadow hidden
1. As owner: `curl -s https://worthwise.marketmantra.tech/api/v1/members -H "Authorization: Bearer <OWNER_ACCESS>"` -> **200**, JSON includes `manage_url`. In the UI click "Manage members in authYantra ->".
2. In authYantra invite a second email as `editor`; use the back link to return to WorthWise.
3. Invitee accepts the invite and logs into WorthWise through the consent flow.
4. As invitee: `GET /api/v1/projects` -> 200 with `[]`; transaction JSON has no shadow amounts.
5. Owner ticks one project for the invitee on the Members page (or `PATCH /api/v1/members/<SUB>/access`). Invitee refetches projects -> only that project. Owner toggles shadow visibility -> invitee sees shadow amounts only after that.
- Result: ____

### 6.3 Role change and removal take effect without logout
- Change the editor to `viewer` in authYantra. Without logging out, after the next token refresh (reload the SPA to force it): `curl -s -o /dev/null -w "%{http_code}\n" -X POST https://worthwise.marketmantra.tech/api/v1/transactions -H "Authorization: Bearer <EDITOR_ACCESS>" -H 'content-type: application/json' -d '<valid transaction body>'` -> **403** (was 2xx as editor).
- Remove the member in authYantra. Within seconds, with the editor's still-unexpired access token: `curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/api/v1/projects -H "Authorization: Bearer <EDITOR_ACCESS>"` -> **401** ("token revoked").
- Proof of delivery: `sudo journalctl -u authyantra-api | grep -i webhook` shows a successful delivery; `sudo -u postgres psql -d worthwise -c "select * from token_revocation order by 1 desc limit 3"` has the new marker.
- Result: ____

### 6.4 Token-type separation, client binding, revocation
```bash
# refresh token as bearer -> 401
curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/api/v1/me -H "Authorization: Bearer <REFRESH>"
# ID token as bearer -> 401
curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/api/v1/me -H "Authorization: Bearer <ID_TOKEN>"
# WorthWise refresh token presented for another client -> error, no tokens
curl -s -X POST https://auth.marketmantra.tech/oauth/token -d grant_type=refresh_token -d refresh_token=<REFRESH> -d client_id=<OTHER_CLIENT_ID>
# webhook with a bad signature -> 401
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://worthwise.marketmantra.tech/webhooks/authyantra \
  -H "X-AuthYantra-Timestamp: $(date +%s)" -H "X-AuthYantra-Signature-256: sha256=deadbeef" -d '{"event":"member.removed"}'
```
Expected: `401`, `401`, a 4xx OAuth error (`invalid_grant`/`invalid_client`) with no `access_token`, `401`. `<OTHER_CLIENT_ID>` is any other registered client (e.g. the MyPurse client from `register_mypurse_client.py`).
Sign-out revokes server-side: click Sign out in WorthWise, then
`curl -s -X POST https://auth.marketmantra.tech/oauth/token -d grant_type=refresh_token -d refresh_token=<REFRESH> -d client_id=client_aHGnlanlnPqoWo1exjQlXA` -> error, not tokens.
- Result: ____

### 6.5 Google sign-in and TOTP
- Sign out. Start WorthWise login; on the consent page use "Continue with Google"; it returns to consent and lands in WorthWise.
- Repeat with a TOTP-enabled account: password -> MFA code -> consent -> WorthWise.
- Expected: both complete (no redirect loop); `GET /api/v1/me` -> 200 afterwards.
- Result: ____

### 6.6 Product admin act-as is audited
```bash
curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/api/v1/projects \
  -H "Authorization: Bearer <PRODUCT_ADMIN_ACCESS>" -H "X-Act-As-Org: <TARGET_ORG_ID>"
sudo -u postgres psql -d worthwise -c "select actor_sub, action, method, path, target_org_id, created_at from audit_log order by created_at desc limit 5"
```
Expected: `200` and one `audit_log` row per request (actor = admin sub, `target_org_id` = target). The same call with a non-admin token -> `403`.
- Result: ____

### 6.7 Existing data intact and reachable by the owner
- Log in as the original owner. Same household, accounts, projects, transactions as before.
- Counts equal the pre-flight numbers (plus any test household from 6.1):
  `sudo -u postgres psql -d worthwise -c "select (select count(*) from household) h, (select count(*) from account) a, (select count(*) from transaction) t;"`
- `GET /api/v1/projects`, `/api/v1/accounts`, `/api/v1/transactions` as owner -> 200 with the original data.
- **GATE: no duplicate household.** `sudo -u postgres psql -d worthwise -c "select owner_user_id, count(*) from household group by 1 having count(*) > 1"` may return only owners that already had several households before the rollout (compare with the pre-flight data), and every `household.auth_org_id` must appear in `/tmp/org_map.json` or belong to a 6.1 test household. A new duplicate means an owner reached the new code before the backfill mapped them: **stop and roll back WorthWise (8.1/8.2)**; the rollout is not done.
- Result: ____

### 6.8 Platform super user after `PLATFORM_ORG_ID`
- Console: log into `https://auth.marketmantra.tech` as the platform admin and open another user's org (e.g. the 6.1 org): the members page loads, not "Organization admin access required".
- WorthWise: sign in as the platform admin and decode the access token (`<PA_ACCESS>` from DevTools):
  `python3 -c "import sys,json,base64;p=sys.argv[1].split('.')[1];print(json.loads(base64.urlsafe_b64decode(p+'='*(-len(p)%4))).get('product_admin'))" <PA_ACCESS>` -> `True`; 6.6 act-as -> `200`.
- Negative: decode a tenant owner's token (the 6.1 user) -> `None`; `curl -s -o /dev/null -w "%{http_code}\n" -X POST https://auth.marketmantra.tech/roles/<THEIR_ORG_ID> -H "Authorization: Bearer <TENANT_OWNER_ACCESS>" -H 'content-type: application/json' -d '{"name":"super_user"}'` -> `403`.
- Result: ____

## 7. Post-flight

1. Logs clean for 15 minutes: `sudo journalctl -u authyantra-api -u worthwise-api --since "15 min ago" --no-pager | grep -iE "error|traceback"`.
2. `alembic current`: AY `009_central_iam`, WW `0006_household_is_active`.
3. `systemctl is-enabled authyantra-api worthwise-api` -> `enabled`; health 200 on both domains.
4. Remove scratch files: `shred -u /tmp/households.json /tmp/org_map.json; rm -rf /tmp/ww-dist-$TS`. Keep the DB dumps and `backup-$TS` dirs for at least a week.
5. Fill the Result lines in section 6 and commit: `docs: central IAM rollout runbook with acceptance results`.
6. Tell the user the known open items (ledger R8/R23): vault encryption-at-rest and the reports shadow-amount leak are still live (Project B); account/budget/instrument/vault lists are still household-wide for restricted members. Local dev now needs `WW_DEV_AUTH_BYPASS=true` in `backend/.env`. Every existing WorthWise session must sign in once more after cutover (old unbound refresh tokens are now `invalid_grant` at `/oauth/token`, ledger R33).

## 8. Rollback

Decide fast: if 6.1 or 6.7 (including its duplicate-household gate) fails, roll back WorthWise first (8.1, 8.2). authYantra's changes are additive and can usually stay.

### 8.1 WorthWise code and SPA
```bash
sudo systemctl stop worthwise-api
cd /opt/worthwise/backend
rm -rf app migrations scripts
cp -a /opt/worthwise/backup-<TS>/{app,migrations,scripts,pyproject.toml,alembic.ini} .
cp -a /opt/worthwise/backup-<TS>/.env .env
sudo rsync -a --delete /opt/worthwise/backup-<TS>/www/ /var/www/worthwise/
```
Do not start it yet; pick the DB path first.

### 8.2 WorthWise database
Migrations 0004-0006 only add columns/tables, so the old code (stamped 0002) normally runs fine on the new schema. Choose, in order of preference:
1. **Leave the schema** and just `sudo systemctl start worthwise-api` (safest; no data risk).
2. **Downgrade** as `worthwise` with `WW_DATABASE_URL_SYNC` set as in Phase C step 4. Targets: from 0006 -> `alembic downgrade 0005_member_org_role`; -> `0004_central_iam`; -> `0003_catchup` (stop here; going below 0003 would remove the catch-up tables the production schema already relied on). One step at a time, `alembic current` after each.
3. **Restore the dump** (last resort, loses data written after the dump): `sudo systemctl stop worthwise-api; sudo -u postgres pg_restore -c --if-exists -d worthwise /tmp/worthwise-<TS>.dump`; then re-check that `ww_app` still has its grants.

Then `sudo systemctl start worthwise-api`, check `/health` and an owner login. Restore the nginx file from `.bak-<TS>` (`nginx -t`, reload) if also removing the webhook route. `ww_system` may stay unused, or be dropped with `DROP OWNED BY ww_system; DROP ROLE ww_system;`. Users must sign in again.

### 8.3 authYantra
```bash
cd /opt/authyantra/auth-service
# 1) optional, BEFORE restoring files (needs the 009 migration file present): downgrade 009 once
venv/bin/alembic downgrade 008_phases1_to_4_enhancements     # confirm id: ls migrations/versions
# 2) stop and restore files
sudo systemctl stop authyantra-api
rm -rf routes services migrations scripts static
cp -a /opt/authyantra/backup-<TS>/{main.py,models.py,schemas.py,config.py,routes,services,migrations,scripts,static,.env} .
sudo systemctl start authyantra-api
```
The 009 downgrade is not idempotent (plain `drop_column`): run it once. Skipping the downgrade is acceptable (old code ignores the extra columns), but then keep the stamp consistent: either restore only code and leave `alembic_version` at 009, or run the downgrade. Last resort: `pg_restore -c --if-exists -d authyantra_prod /tmp/authyantra_prod-<TS>.dump`.

### 8.4 Token compatibility
- authYantra's token changes (`aud`, `iss`, `app_id`, plus the new `org_id`, `org_role`, `permissions` claims) are backward-compatible: other verifiers ignore extra claims, so an AY rollback does not break already-deployed consumers (e.g. MyPurse).
- The WorthWise `type=access` check (refresh/ID tokens rejected as bearers) and the org-claim requirements are **not reversible without redeploying the old WW code**. New WW against an old AY (no `org_id`/`org_role` claims) will answer 400/403 to everyone. Roll back WW and AY together, or neither.
- Data written under the new model (orgs, `household_member.org_role`, `audit_log`, `token_revocation`) is not translated back; old code ignores it.
