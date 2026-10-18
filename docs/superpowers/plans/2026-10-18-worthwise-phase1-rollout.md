# WorthWise Phase 1 (ledger): production rollout runbook

Status: DRAFT, not yet executed. Every production step needs the user's explicit go-ahead.
Spec: `docs/superpowers/specs/2026-10-18-worthwise-phase1-ledger-design.md` (section 8 = acceptance).
Branch: `feat/phase1-ledger` (wothWise only; authYantra is untouched).
Style and facts follow `2026-10-17-authyantra-central-iam-rollout.md`.

Items marked **VERIFY ON SERVER** could not be confirmed from the repo; check them before relying on them.

## 0. Facts and conventions

- One VPS `200.97.160.153`. `ssh -i ~/.ssh/worthwise_deploy worker@200.97.160.153` (workstation Git Bash path: `/c/Users/janis/.ssh/worthwise_deploy`).
- `worker` owns `/opt/worthwise/backend` and `/var/www/worthwise`. `worker` has **passwordless sudo only for**: `systemctl restart authyantra-api`, `systemctl stop|start worthwise-api`, `nginx -t`, `systemctl reload nginx`, and `sudo -u postgres psql` / `pg_dump`. Anything else (editing nginx files, `pg_restore` via other forms, `journalctl`, rsync into root-owned paths) needs the interactive **sudo password**. Never paste it into this file or any script.
- No Docker. systemd + venv. `/opt/worthwise` is not a git clone; deploys are package (tar) on the workstation, `scp`, extract on the server.
- Service `worthwise-api`: `/opt/worthwise/backend` (venv `venv/`), `127.0.0.1:8001`, `.env` in that dir with the `WW_` prefix.
- Alembic reads `WW_DATABASE_URL_SYNC` from `.env`, which connects as the schema owner `worthwise` (non-superuser). Migrations therefore run under FORCE RLS as that owner: 0007 needs no data change, 0008 lifts FORCE itself inside its transaction and restores it. (**VERIFY ON SERVER** that `.env` has `WW_DATABASE_URL_SYNC`; if not, export it for the migration as `postgresql+psycopg://worthwise:<WW_OWNER_PASSWORD>@localhost:5432/worthwise`, then `unset` it.)
- Migration chain: production head is `0006_household_is_active`. Phase 1 adds `0007_phase1_ledger` and `0008_opening_entries` (ids confirmed from `backend/migrations/versions`).
- nginx site file: `/etc/nginx/sites-available/worthwise-marketmantra-tech`. Domains are `.tech` only.
- Placeholders: `<TS>` (backup timestamp), `<WW_OWNER_PASSWORD>`, `<ACCESS>` / `<VIEWER_ACCESS>` / `<OTHER_HH_ACCESS>` (bearer tokens from DevTools, Network tab, `POST /oauth/token` response), `<ACCT_ID>`, `<TXN_ID>`.
- On the VPS, once per session: `export TS=$(date +%Y%m%d-%H%M%S)` (write it down). The **same `TS` must be used on both sides**: also `export TS=<that value>` in the workstation shell below, or the tarball names (`ww-backend-$TS.tgz`) will not match between workstation and VPS.
- On the workstation (Git Bash):
  ```bash
  export VPS=worker@200.97.160.153
  export SSHK="-i $HOME/.ssh/worthwise_deploy"
  export TS=<same value as on the VPS>
  ```

### Lessons from the last rollout (obey them)

1. **Never run any deploy step under `umask 077`.** SPA files must be 644 and dirs 755 (the last rollout left the site returning 403). Run `umask` at the start of each session and expect `0022`; the SPA step also fixes modes explicitly.
2. Never pipe `pip show ... | head` under `set -o pipefail`. Use `venv/bin/python -c "import <pkg>"` instead.
3. Code is deployed by packaging (tar, excluding `__pycache__`) on the workstation, `scp` to `~/rollout/`, extract on the server.
4. Stop `worthwise-api` **before** migrating.

## 1. Pre-flight (nothing changes yet)

1. The final whole-branch review of `feat/phase1-ledger` is done, tests pass, and the branch is the release candidate.
2. Backups on the VPS:
   ```bash
   umask            # expect 0022; if 0077, run: umask 022
   mkdir -p /opt/worthwise/backup-$TS
   cd /opt/worthwise/backend
   cp -a app migrations scripts pyproject.toml alembic.ini .env /opt/worthwise/backup-$TS/
   cp -a /var/www/worthwise /opt/worthwise/backup-$TS/www
   chmod 700 /opt/worthwise/backup-$TS; chmod 600 /opt/worthwise/backup-$TS/.env
   sudo -u postgres pg_dump -Fc worthwise > /opt/worthwise/backup-$TS/worthwise.dump
   ls -l /opt/worthwise/backup-$TS/worthwise.dump
   chmod 600 /opt/worthwise/backup-$TS/worthwise.dump      # dump and CSVs live here (700 dir), not in world-readable /tmp
   ```
   Verify: dump non-empty; backup dir populated (`ls /opt/worthwise/backup-$TS /opt/worthwise/backup-$TS/www`). The dump is the fallback rollback for 0008.
3. Alembic state: `cd /opt/worthwise/backend && venv/bin/alembic current` -> expect `0006_household_is_active`. Anything else: stop and ask the user.
4. Health baseline, all 200:
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8001/health        # on the VPS
   curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/
   curl -s -o /dev/null -w "%{http_code}\n" https://auth.marketmantra.tech/health
   ```
5. **Opening-balance gate.** 0008 refuses to run if account 3100 itself has a non-zero opening balance:
   ```bash
   sudo -u postgres psql -d worthwise -c "SELECT household_id, code, name, opening_balance FROM account WHERE opening_balance <> 0 ORDER BY household_id, code"
   ```
   Read the list. If any row has `code = '3100'`, **stop and ask the user** (3100 becomes the offset account; its own balance must be dealt with first).
   Then record what 3100 is in each household before 0008 adopts it:
   ```bash
   sudo -u postgres psql -d worthwise -c "SELECT h.id AS household_id, a.code, a.name, a.type, a.system_locked FROM household h LEFT JOIN account a ON a.household_id = h.id AND a.code = '3100' ORDER BY h.id"
   ```
   Expect `Opening Balance` / `equity` on every row (system_locked may be `f` today; 0008 sets it). A household with no 3100 row gets one created. If any 3100 has another name or type, **stop and ask the user** (0008 would adopt a user account as the offset account).
6. **Books-balance gate.** Posted debits must equal credits per household (0008 verifies this too and would abort):
   ```bash
   sudo -u postgres psql -d worthwise -c "
   SELECT t.household_id,
          sum(l.amount) FILTER (WHERE l.direction='debit')  AS debits,
          sum(l.amount) FILTER (WHERE l.direction='credit') AS credits
   FROM transaction_line l JOIN \"transaction\" t ON t.id = l.transaction_id
   WHERE t.status = 'posted' AND t.deleted_at IS NULL
   GROUP BY t.household_id
   HAVING coalesce(sum(l.amount) FILTER (WHERE l.direction='debit'),0)
       <> coalesce(sum(l.amount) FILTER (WHERE l.direction='credit'),0)"
   ```
   Expected: **0 rows**. Any row: stop and ask the user.
   (VERIFY ON SERVER: table/column names `transaction`, `transaction_line`, `status`, `deleted_at`, `direction`; they match the repo models.)
7. **Record the before-balances** (hard-gate evidence; one row per account, `opening_balance` plus net posted lines on the account's normal side; includes inactive accounts):
   ```bash
   sudo -u postgres psql -d worthwise -At -F ',' -c "
   SELECT a.household_id, a.code,
          a.opening_balance + coalesce(sum(
            CASE WHEN l.direction::text = a.normal_balance::text THEN l.amount ELSE -l.amount END
          ), 0) AS balance
   FROM account a
   LEFT JOIN (transaction_line l JOIN \"transaction\" t
              ON t.id = l.transaction_id AND t.status = 'posted' AND t.deleted_at IS NULL)
          ON l.account_id = a.id
   GROUP BY a.household_id, a.code, a.opening_balance
   ORDER BY a.household_id, a.code" > /opt/worthwise/backup-$TS/balances-before.csv
   chmod 600 /opt/worthwise/backup-$TS/balances-before.csv; wc -l /opt/worthwise/backup-$TS/balances-before.csv; sha256sum /opt/worthwise/backup-$TS/balances-before.csv
   ```
   Verify: one line per account (compare with `SELECT count(*) FROM account`). Keep the file and copy it to the workstation too (`scp $SSHK $VPS:/opt/worthwise/backup-$TS/balances-before.csv .`). Also save: `SELECT (SELECT count(*) FROM household) h, (SELECT count(*) FROM account) a, (SELECT count(*) FROM \"transaction\") t` (inside a double-quoted `-c` as above).

## 2. Phase A: nginx upload limit

Needs the sudo password. Back up, then edit `/etc/nginx/sites-available/worthwise-marketmantra-tech`: inside the HTTPS `server {}` block add `client_max_body_size 11m;` to the existing `location /api/ { ... }` block. Attachments are capped at 10 MiB by the app (`WW_ATTACHMENT_MAX_BYTES`); 11m leaves multipart overhead room, and oversize uploads are refused by nginx before reaching the app.
```bash
sudo cp /etc/nginx/sites-available/worthwise-marketmantra-tech /etc/nginx/sites-available/worthwise-marketmantra-tech.bak-$TS
sudo nano /etc/nginx/sites-available/worthwise-marketmantra-tech     # add: client_max_body_size 11m;  inside location /api/
sudo nginx -t && sudo systemctl reload nginx
```
Verify: `nginx -t` OK; `sudo nginx -T | grep -n client_max_body_size` (needs sudo password) shows `11m` inside the `/api/` location (any `/webhooks/` location keeps its own `1m`).

## 3. Phase B: attachment storage

```bash
mkdir -p /opt/worthwise/data/attachments
chmod 700 /opt/worthwise/data/attachments
ls -ld /opt/worthwise/data/attachments          # expect drwx------ worker worker
```
`worker` owns it (it runs the service; **VERIFY ON SERVER** that the systemd unit `User=` is `worker`). First check it is not already there: `grep -c '^WW_ATTACHMENT_DIR=' /opt/worthwise/backend/.env` (expect 0; if 1, edit that line instead of appending). Add to `/opt/worthwise/backend/.env` (setting `attachment_dir` in `backend/app/core/config.py`, env prefix `WW_`; the code default is the same path, setting it makes it explicit):
```
WW_ATTACHMENT_DIR=/opt/worthwise/data/attachments
```
Then `chmod 600 /opt/worthwise/backend/.env`. **Backups from now on must include `/opt/worthwise/data/attachments`** alongside the DB dump (files are never deleted from disk in Phase 1, so the dir only grows).

## 4. Phase C: stop, deploy, migrate, verify balances, start

1. **Stop WorthWise (downtime starts here):**
   ```bash
   sudo systemctl stop worthwise-api; systemctl is-active worthwise-api     # expect: inactive
   ```
2. **Package and ship the code** (workstation, branch `feat/phase1-ledger`, clean tree; `.env` and `venv` are never included):
   ```bash
   cd wothWise/backend
   git status --short                       # must be clean
   tar --exclude='__pycache__' --exclude='*.pyc' -czf /tmp/ww-backend-$TS.tgz app migrations scripts pyproject.toml alembic.ini
   ssh $SSHK $VPS 'mkdir -p ~/rollout'
   scp $SSHK /tmp/ww-backend-$TS.tgz $VPS:~/rollout/
   ```
   On the VPS (check `umask` is `0022` first):
   ```bash
   cd /opt/worthwise/backend && rm -rf app migrations scripts
   tar -xzf ~/rollout/ww-backend-$TS.tgz
   ls migrations/versions | grep -E "0007|0008"      # both present
   ```
3. Install dependencies and verify the import **before** migrating:
   ```bash
   cd /opt/worthwise/backend
   venv/bin/pip install -e .          # or: venv/bin/pip install -r requirements.txt
   venv/bin/python -c "import app.main; print('import ok')"
   ```
   Verify: `import ok`. If it raises a missing module, install it and retry. Do not continue until this passes.
4. **Migrate as the schema owner** (`.env` supplies `WW_DATABASE_URL_SYNC`, user `worthwise`; the service stays stopped):
   ```bash
   cd /opt/worthwise/backend
   venv/bin/alembic current                       # 0006_household_is_active
   venv/bin/alembic upgrade head                  # 0007_phase1_ledger -> 0008_opening_entries
   venv/bin/alembic current                       # expect 0008_opening_entries (head)
   ```
   If `upgrade` fails, 0008 is transactional and rolls back by itself; read the error, keep the service stopped, and go to section 8 (do not retry blindly). Verify: head is `0008_opening_entries`; `sudo -u postgres psql -d worthwise -c "SELECT relname, relforcerowsecurity FROM pg_class WHERE relname IN ('household','project','account','transaction','transaction_line')"` shows `t` for all five (FORCE restored).
   Also verify the app role can write the new templates table (else "Save as template" fails with 500):
   ```bash
   sudo -u postgres psql -d worthwise -tAc "SELECT has_table_privilege('ww_app','transaction_template','INSERT')"      # expect t
   ```
   If `f`: stop and ask the user (grant missing from 0007; do not start the service).
5. **Balance comparison (HARD GATE).** Re-run the pre-flight step 7 query (same text; `opening_balance` is now 0 and the opening amounts are posted lines, so the formula is unchanged), writing to `/opt/worthwise/backup-$TS/balances-after.csv`, then:
   ```bash
   diff /opt/worthwise/backup-$TS/balances-before.csv /opt/worthwise/backup-$TS/balances-after.csv
   ```
   Expected differences, and only these: the **3100 Opening Balance** row of each household (new or changed by exactly the sum of the offsets). **Every other account's line must be identical.** Also:
   ```bash
   sudo -u postgres psql -d worthwise -c "SELECT count(*) FROM account WHERE opening_balance <> 0"      # expect 0
   ```
   and re-run the pre-flight step 6 books-balance query (expect 0 rows).
   If anything else differs: **stop, keep the service stopped, roll back (section 8)**. The rollout is not done.
6. **Start WorthWise (downtime ends):**
   ```bash
   sudo systemctl start worthwise-api && sleep 2 && systemctl is-active worthwise-api
   curl -s http://127.0.0.1:8001/health
   sudo journalctl -u worthwise-api -n 40 --no-pager      # needs the sudo password
   ```
   Verify: `active`, health 200, no tracebacks, no `permission denied`.

## 5. Phase D: ship the SPA

Build on the workstation (never under `umask 077`: run `umask` first, expect `0022`):
```bash
cd wothWise/frontend
umask                                    # expect 0022
npm ci
export VITE_OIDC_ISSUER=https://auth.marketmantra.tech
export VITE_OIDC_CLIENT_ID=client_aHGnlanlnPqoWo1exjQlXA
export VITE_OIDC_REDIRECT_URI=https://worthwise.marketmantra.tech/callback
export VITE_AUTHYANTRA_CONSOLE_URL=https://auth.marketmantra.tech
npm run build
tar -czf /tmp/ww-dist-$TS.tgz -C dist .
scp $SSHK /tmp/ww-dist-$TS.tgz $VPS:~/rollout/
```
On the VPS (`worker` owns `/var/www/worthwise`, so no sudo is needed):
```bash
umask 022
cd /var/www/worthwise && find . -mindepth 1 -delete                     # the pre-flight SPA backup covers a bad copy
tar -xzf ~/rollout/ww-dist-$TS.tgz --no-same-permissions
find /var/www/worthwise -type d -exec chmod 755 {} +
find /var/www/worthwise -type f -exec chmod 644 {} +
```
Verify:
- `find /var/www/worthwise ! -perm -o=r` prints nothing; `ls -ld /var/www/worthwise` shows 755.
- `curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/` -> `200` (not 403).
- `curl -s https://worthwise.marketmantra.tech/ | grep -o 'assets/[^"]*\.js'` shows the new bundle; `grep -rl "localhost" /var/www/worthwise` is inspected (vendor bundles may contain a harmless fallback string; what matters is that no API base URL points at localhost, e.g. `grep -rho 'https\?://[a-z0-9.:-]*' /var/www/worthwise | sort -u` lists only `.tech` hosts).
(VERIFY ON SERVER: the redirect path `/callback` and the env var names match `frontend/src/lib/auth.ts`.)

## 6. Smoke test (spec section 8 acceptance)

Use a private browser window for browser steps. Tokens come from DevTools. Write outcome and date on each "Result" line. Test data created here is real production data in the owner's household: use throwaway names ("Smoke test"), and void or reverse the entries afterwards.

### 6.1 Codes (spec 8.1)
- Browser: Chart of accounts -> add a child under 5100 with no code -> expect 5110, then another -> 5120; a child under 5110 -> 5111; a new top-level expense -> next free `5x00`.
- curl: `curl -s "https://worthwise.marketmantra.tech/api/v1/accounts/next-code?parent_account_id=<ACCT_ID_5100>" -H "Authorization: Bearer <ACCESS>"` -> the next child code.
- Result: ____

### 6.2 Headings (spec 8.2)
- Browser: new transaction with a line on 5000 Expenses -> refused with a message. The same on 5300 -> accepted.
- curl: `POST /api/v1/transactions` with a line on the 5000 account id -> 4xx with a message, not 2xx.
- Result: ____

### 6.3 Correcting (spec 8.3)
- Void: `curl -s -X POST https://worthwise.marketmantra.tech/api/v1/transactions/<TXN_ID>/void -H "Authorization: Bearer <ACCESS>" -H 'content-type: application/json' -d '{"reason":"smoke"}'` -> 200; with no reason -> 422. The entry disappears from the account's ledger and balance.
- Correct: `POST /api/v1/transactions/<TXN_ID>/correct` with a new body -> 201; the ledger shows exactly one posted replacement linked to the voided original.
- Reverse: `POST /api/v1/transactions/<TXN_ID>/reverse` -> 201; the account's net movement across the original and the reversal is 0.
- Result: ____

### 6.4 Ledger (spec 8.4)
- As owner: `curl -s https://worthwise.marketmantra.tech/api/v1/accounts/<ACCT_ID>/ledger -H "Authorization: Bearer <ACCESS>"` -> 200; the closing balance equals that account's balance in `GET /api/v1/accounts`.
- As a member **without shadow access** (`<VIEWER_ACCESS>`): the same ledger -> 200, and no hidden amount can be derived (running balance and totals use primary amounts only; compare with the owner's figures on a project that has shadow amounts).
- **Known limitation (ruling R12, deferred to Phase 8):** an entry split on one side only (one line with a shadow part, the other line without) can let a restricted member derive the hidden amount by subtracting the visible lines. Spec acceptance 8.4b is not fully met for such entries. Do not treat this as a smoke failure; smoke-test shadow hiding with entries split on both sides.
- Result: ____

### 6.5 Opening entries (spec 8.5; hard gate)
- Section 4 step 5 already proved after-balances equal before-balances. Re-confirm live: re-run the balance query; apart from the 3100 rows and any smoke entries you created, it still matches `/opt/worthwise/backup-$TS/balances-before.csv`.
- `sudo -u postgres psql -d worthwise -c "SELECT household_id, code, name, system_locked FROM account WHERE code='3100'"` -> one row per household, `system_locked = t`, name `Opening Balance`.
- Browser: the Chart shows 3100 Opening Balance holding the offsets; each previously non-zero account shows an opening entry in its ledger.
- Result: ____

### 6.6 Lock date (spec 8.6)
- First read the original: `curl -s https://worthwise.marketmantra.tech/api/v1/households/current/lock-date -H "Authorization: Bearer <ACCESS>"` and write it down.
- As owner: `curl -s -X PUT https://worthwise.marketmantra.tech/api/v1/households/current/lock-date -H "Authorization: Bearer <ACCESS>" -H 'content-type: application/json' -d '{"lock_date":"<YYYY-MM-DD>"}'` -> 200 (choose a date after your smoke entries).
- Edit, void or correct an entry dated on or before the lock date -> 4xx; a reverse dated after the lock date -> 201.
- As a non-owner (`<VIEWER_ACCESS>` or an editor): the same PUT -> `403`.
- **Restore the original lock date** (`null` if it was null).
- Result: ____

### 6.7 Attachments (spec 8.7)
- As owner: `curl -s -X POST https://worthwise.marketmantra.tech/api/v1/transactions/<TXN_ID>/attachment -H "Authorization: Bearer <ACCESS>" -F file=@receipt.pdf` -> 200; `GET` the same URL -> 200 with the file; the file exists under `/opt/worthwise/data/attachments` (`ls -l`, not world-readable).
- Another household's user (`<OTHER_HH_ACCESS>`), or a member with no access to the project: `GET .../attachment` -> `404` (not 403).
- nginx limit: upload a file larger than 11 MB -> `413` from nginx (not an app error); a 10-11 MB file -> the app's own 4xx limit message.
- Result: ____

### 6.8 Tests (spec 8.8)
- Confirmed pre-release on the workstation: backend and frontend suites green on the release-candidate commit (record commit hash and counts). Nothing to run on the server.
- Result: ____

### 6.9 Existing data intact
- Log in as the original owner. Same households, accounts, projects and transactions. Counts equal the pre-flight `h/a/t` numbers plus: one opening entry per previously non-zero account, any 3100 / "Personal" project 0008 created, and your smoke entries.
- Result: ____

## 7. Post-flight

1. Logs clean for 15 minutes: `sudo journalctl -u worthwise-api --since "15 min ago" --no-pager | grep -iE "error|traceback"` (needs sudo password).
2. `venv/bin/alembic current` -> `0008_opening_entries (head)`; `systemctl is-enabled worthwise-api` -> `enabled`; health 200 on both domains.
3. Tidy up: remove `/tmp/ww-dist-*` and `~/rollout/*.tgz`; keep the dump, `backup-$TS` and both balances CSVs for at least a week.
4. Confirm the backup procedure now includes `/opt/worthwise/data/attachments`.
5. Fill the Result lines in section 6 and commit: `docs: phase-1 ledger rollout results`.

## 8. Rollback

Trigger: any difference in the section 4 step 5 comparison, a failed migration, or a failed smoke item that cannot be fixed forward. Decide fast; the service stays stopped until the chosen path is done.

### 8.1 Database (choose one, in order of preference)
1. **Downgrade** (service stopped, the new migration files still in place, i.e. before 8.2):
   ```bash
   sudo systemctl stop worthwise-api
   cd /opt/worthwise/backend
   venv/bin/alembic downgrade 0006_household_is_active     # 0008 first (restores opening_balance columns, removes the entries/3100/project it created), then 0007
   venv/bin/alembic current                                # expect 0006_household_is_active
   ```
   Then re-run the pre-flight step 7 query to `/opt/worthwise/backup-<TS>/balances-rollback.csv` and `diff` it against `/opt/worthwise/backup-<TS>/balances-before.csv`: must be identical. Entries users created after cutover are not translated back.
2. **Restore the dump** (last resort; loses data written after the dump):
   ```bash
   sudo -u postgres pg_restore -c --if-exists -d worthwise < /opt/worthwise/backup-<TS>/worthwise.dump
   ```
   (`pg_restore` may need the sudo password.) Then confirm `ww_app` still has its grants and `alembic current` is `0006_household_is_active`.

### 8.2 Code and SPA
```bash
sudo systemctl stop worthwise-api
cd /opt/worthwise/backend && rm -rf app migrations scripts
cp -a /opt/worthwise/backup-<TS>/{app,migrations,scripts,pyproject.toml,alembic.ini} .
umask 022
cd /var/www/worthwise && find . -mindepth 1 -delete
cp -a /opt/worthwise/backup-<TS>/www/. /var/www/worthwise/
find /var/www/worthwise -type d -exec chmod 755 {} + ; find /var/www/worthwise -type f -exec chmod 644 {} +
```
Restore `.env` from the backup only if it was edited badly (`WW_ATTACHMENT_DIR` is ignored by the old code, so it can stay).

Then `sudo systemctl start worthwise-api`, check `/health` and an owner login (`curl -s -o /dev/null -w "%{http_code}\n" https://worthwise.marketmantra.tech/` must be 200, not 403). The nginx `client_max_body_size 11m;` is harmless to keep; the `.bak-<TS>` file is the restore point if you want it gone (`sudo cp` it back, `nginx -t`, reload). The attachments dir can stay; old code ignores it.
