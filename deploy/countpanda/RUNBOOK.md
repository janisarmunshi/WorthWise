# CountPanda go-live runbook

Moves the live site from worthwise.marketmantra.tech to **countpanda.com** and sign-in from
auth.marketmantra.tech to **auth.marketyantra.com**, on the same server (200.97.160.153).
The old addresses keep working until step 7, then forward (308) to the new ones.

Who does what: **Owner** steps need the sudo password. **Claude** steps use the worker
account's existing access (passwordless sudo for service stop/start/restart, nginx -t/reload,
psql and pg_dump). Nothing here deletes data.

DNS is already done (checked 2026-12-25): countpanda.com, www.countpanda.com and
auth.marketyantra.com all point at 200.97.160.153.

## 1. Owner: new addresses and settings backup (nothing changes for users yet)

Copy `nginx-setup.sh` to the server, then:

```bash
sudo bash nginx-setup.sh prepare
# root-only copies of both settings files, before anyone edits them
sudo install -d -m 700 -o root -g root /root/env-backups
sudo cp /opt/worthwise/backend/.env       /root/env-backups/worthwise.env.20261225
sudo cp /opt/authyantra/auth-service/.env /root/env-backups/authyantra.env.20261225
```

`prepare` saves `/etc/nginx` to `/etc/nginx-backup-countpanda.tgz`, gets certificates for
the three new names, and serves them. Check: `https://countpanda.com` shows the current site and `https://auth.marketyantra.com/health` answers.

## 2. Claude: backups

Exactly these commands; every code archive leaves out `.env` and its `.env.*` copies, so no
backup folder ever holds a secret:

```bash
W=/opt/worthwise/backup-20261225-countpanda; A=/opt/authyantra/backup-20261225-countpanda
mkdir -p "$W" "$A"
sudo -n -u postgres pg_dump -Fc worthwise       > "$W/worthwise.dump"
sudo -n -u postgres pg_dump -Fc authyantra_prod > "$A/authyantra_prod.dump"
tar -czf "$W/backend-code.tgz" --exclude='.env' --exclude='.env.*' --exclude=venv --exclude=__pycache__ -C /opt/worthwise backend
tar -czf "$W/web.tgz" -C /var/www worthwise
tar -czf "$A/code.tgz" --exclude='.env' --exclude='.env.*' --exclude=venv --exclude=__pycache__ --exclude=static -C /opt/authyantra auth-service
tar -czf "$A/static.tgz" -C /opt/authyantra/auth-service static
for f in "$W"/*.tgz "$A"/*.tgz; do tar -tzf "$f" | grep -E '(^|/)\.env' && echo "STOP: $f holds a settings file"; done
```

The last line must print nothing.

## 3. Claude: authYantra client record (dry run, then apply)

Copy `auth-service/scripts/move_worthwise_client.py` (authYantra commit 33a153a) to
`/opt/authyantra/auth-service/scripts/`, then from `/opt/authyantra/auth-service`:

```bash
venv/bin/python scripts/move_worthwise_client.py           # shows the change
venv/bin/python scripts/move_worthwise_client.py --apply   # writes it
```

It renames the "WorthWise" app to CountPanda, adds `https://countpanda.com/callback` (the old
callback stays, so sign-in keeps working on both until the switch), and points the webhook at
`https://countpanda.com/webhooks/authyantra` (already served since step 1).

## 4. Claude: the switch (do 4a–4c back to back, about a minute)

People signed in will be asked to sign in again: tokens issued under the old address no
longer pass the check. That is the agreed hard switch.

**4a. authYantra** `/opt/authyantra/auth-service/.env`:

| Setting | New value |
|---|---|
| `ISSUER` | `https://auth.marketyantra.com` |
| `FRONTEND_URL` | `https://auth.marketyantra.com` |
| `CORS_ORIGINS` | add `https://auth.marketyantra.com,https://countpanda.com` (keep the others) |

Replace the console files in `/opt/authyantra/auth-service/static` with the build from
authYantra branch `countpanda` (grep the bundle first: only `localhost:3000` and
`countpanda.com` may appear). Then `sudo -n systemctl restart authyantra-api`.

**4b. WorthWise** `/opt/worthwise/backend/.env`:

| Setting | New value |
|---|---|
| `WW_OIDC_ISSUER` | `https://auth.marketyantra.com` |
| `WW_OIDC_JWKS_URL` | `https://auth.marketyantra.com/.well-known/jwks.json` |
| `WW_AUTHYANTRA_BASE_URL` | `https://auth.marketyantra.com` |
| `WW_AUTHYANTRA_CONSOLE_URL` | `https://auth.marketyantra.com` |
| `WW_OIDC_REDIRECT_URI` | `https://countpanda.com/callback` |
| `WW_FRONTEND_BASE_URL` | `https://countpanda.com` |
| `WW_CORS_ORIGINS` | `["https://countpanda.com","https://marketmantra.tech"]` |

`WW_OIDC_AUDIENCE` and `WW_SMTP_FROM` stay as they are (mail sender names are in the code).

**4c.** Deploy the WorthWise backend files and the whole of `frontend/dist` from the merged
release (no migrations; database stays at 0033), then `sudo -n systemctl stop worthwise-api`
and `start`.

## 5. Claude: checks

- on the server `curl 127.0.0.1:8001/health` → ok (the site's own `/health` is a web page); `https://auth.marketyantra.com/health` → ok
- `https://auth.marketyantra.com/.well-known/openid-configuration` → `"issuer": "https://auth.marketyantra.com"`
- pages `/`, `/ghana/`, `/articles/` → 200, say CountPanda
- Owner signs in once at https://countpanda.com end to end (sign in, dashboard loads, sign out)

## 6. Owner: forward the old addresses

```bash
sudo bash nginx-setup.sh forward
```

Check: `curl -I https://worthwise.marketmantra.tech/ghana/` → `308`, `location: https://countpanda.com/ghana/`;
`curl -I https://auth.marketmantra.tech/health` → `308` to auth.marketyantra.com.
The old certificates stay and keep renewing, so the forwarding keeps working over https.

## 7. Owner: outside the server

- Search Console: add and verify `https://countpanda.com`, then use **Change of Address**
  from the old property to the new one.
- Google sign-in is not switched on today (no `GOOGLE_*` settings on the server). If it is ever
  turned on, add `https://auth.marketyantra.com` as the return address in Google Cloud first.
- Microsoft sign-in (only if an organisation uses it): add the new return address in the
  Azure app registration.
- marketmantra.tech → countpanda.com forwarding is the owner's own change (not in this script).
- A trademark lawyer for the CountPanda name before spending on marketing.

## 8. Owner: real 404s (added 2027-01-01, after the web build that writes `dist/404.html` is live)

Copy the current `nginx-setup.sh` to the server, then:

```bash
sudo bash nginx-setup.sh notfound
```

It rewrites only the `location /` of the countpanda.com site (the saved original is
`sites-available/countpanda-com.before-notfound`, and `nginx -t` must pass or nothing changes):
unknown addresses answer **404** with `/404.html`; the app's own screens (`/loans`, `/reports`…),
`/borrower` and `/callback` still get the app shell, now with `X-Robots-Tag: noindex`; the
security-headers include is kept; `/families` → `/ghana/` and `/business` → `/family-business/`
become 301s; `site.webmanifest` gets its proper type.

Check from outside: `curl -I https://countpanda.com/nonexistent/` → `404`;
`curl -I https://countpanda.com/loans` → `200` with `x-robots-tag: noindex`;
`curl -I https://countpanda.com/india/` → `200`; sign in once and open a screen by its address.

## Rolling back

| Step | Undo |
|---|---|
| 8 real 404s | `sudo bash nginx-setup.sh rollback-notfound` (unknown addresses show the home page again) |
| 6 forwarding | `sudo bash nginx-setup.sh rollback-forward` (old addresses serve the site again; new ones keep working) |
| 1 nginx, before step 4 only | `sudo bash nginx-setup.sh rollback` (restores all of `/etc/nginx`; the new addresses stop, so never after the switch) |
| 3 client record | the old callback was kept; rename back in the console if wanted |
| 4a authYantra | owner copies `/root/env-backups/authyantra.env.20261225` back, restore `static.tgz`, restart |
| 4b–4c WorthWise | owner copies `/root/env-backups/worthwise.env.20261225` back, restore backend tgz and `web.tgz`, stop/start |

Rolling back 4a without 4b (or the other way round) breaks sign-in: undo both together.

## 9. Visit counts with Umami (added 2027-01-02; the dashboard is reachable only through an SSH tunnel)

Umami runs in a container on the server, uses its own `umami` database in the existing Postgres, and listens on
127.0.0.1:3002 only. nginx passes on exactly two addresses, `/u/script.js` and `/u/api/send`; everything else under
`/u/` is 404. Secrets are generated on the server into `/etc/umami/umami.env` (root only) and never printed.

1. Owner, on the server, from the repo copy (with the phone hotspot):
   ```bash
   sudo bash deploy/countpanda/umami-setup.sh install
   sudo bash deploy/countpanda/umami-setup.sh status
   curl -sI https://countpanda.com/u/script.js | head -1     # 200
   curl -sI https://countpanda.com/u/login | head -1         # 404: the dashboard is not public
   ```
2. Owner, on your own computer: open the tunnel and keep that window open while you use the dashboard.
   ```bash
   ssh -i ~/.ssh/worthwise_deploy -L 3002:127.0.0.1:3002 worker@200.97.160.153
   ```
   Then open http://localhost:3002. First login is `admin` / `umami`; choose a new password when asked (only you
   know it). Add a website: name CountPanda, domain `countpanda.com`. Copy its website ID (not secret) and send it
   to Claude.
3. Claude: put the ID in `frontend/.env.production` as `VITE_UMAMI_WEBSITE_ID`, release the web build together
   with the privacy notice that describes Umami (`LEGAL_UPDATED` = release date), then check that one visit shows
   in the dashboard and that a browser with Do Not Track on is not counted.

Nightly backups pick up the `umami` database by themselves once it exists (`BACKUP_OPTIONAL_DBS`).

Undo: `sudo bash deploy/countpanda/umami-setup.sh remove` stops the container and unhooks nginx; the visit counts
stay in the `umami` database. Release a web build without `VITE_UMAMI_WEBSITE_ID` (and the notice back) to drop
the tag. Deleting the counts too cannot be undone: `sudo -u postgres dropdb umami`.
