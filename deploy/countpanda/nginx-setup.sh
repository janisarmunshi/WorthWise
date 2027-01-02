#!/usr/bin/env bash
# CountPanda web addresses on the VPS. Run as root (sudo), from any folder:
#   sudo bash nginx-setup.sh prepare    # 1. backs up nginx, gets certificates, serves countpanda.com,
#                                       #    www.countpanda.com and auth.marketyantra.com (old addresses untouched)
#   sudo bash nginx-setup.sh forward    # 2. after the switch: old addresses forward (308) to the new ones
#   sudo bash nginx-setup.sh rollback-forward  # undoes step 2 only; the new addresses keep working
#   sudo bash nginx-setup.sh rollback   # puts back ALL nginx settings saved by "prepare" (new addresses stop)
#   sudo bash nginx-setup.sh notfound   # 3. unknown addresses get the 404 page; only the app's own screens get the app shell
#   sudo bash nginx-setup.sh rollback-notfound  # undoes step 3 only
# Every step runs "nginx -t" before reloading; on a failed test nothing is reloaded.
set -euo pipefail

NGINX_ETC=${NGINX_ETC:-/etc/nginx}   # overridable only so the test can use a scratch folder
AVAIL=$NGINX_ETC/sites-available
ENABLED=$NGINX_ETC/sites-enabled
BACKUP=$(dirname "$NGINX_ETC")/nginx-backup-countpanda.tgz   # beside the folder, not inside it
WEBROOT=/var/www/html   # where the current sites already answer certificate checks

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }

reload() { nginx -t && systemctl reload nginx && echo "nginx reloaded"; }

acme_only() { # $1 = server names; a port-80 block that answers certificate checks and sends the rest to https
cat <<EOF
server {
    listen 80;
    listen [::]:80;
    server_name $1;
    location /.well-known/acme-challenge/ { root $WEBROOT; }
    location / { return 301 https://\$host\$request_uri; }
}
EOF
}

tls() { # $1 = certificate name
cat <<EOF
    listen [::]:443 ssl http2;
    listen 443 ssl http2;
    ssl_certificate /etc/letsencrypt/live/$1/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$1/privkey.pem;
    include /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;
EOF
}

countpanda_site() { # the same blocks as worthwise.marketmantra.tech today, under the new name
cat <<EOF
server {
    server_name countpanda.com;

    root /var/www/worthwise;
    index index.html;

    location /.well-known/acme-challenge/ {
        root $WEBROOT;
    }

    location /webhooks/ {
        proxy_pass http://127.0.0.1:8001/webhooks/;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        client_max_body_size 1m;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8001/api/;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        client_max_body_size 11m;
    }

    location /assets/ {
        expires 1y;
        add_header Cache-Control "public, immutable";
        try_files \$uri =404;
    }

    location / {
        try_files \$uri \$uri/ /index.html;
        add_header Cache-Control "no-cache";
    }

$(tls countpanda.com)
}

server {
    server_name www.countpanda.com;
    location /.well-known/acme-challenge/ { root $WEBROOT; }
    location / { return 308 https://countpanda.com\$request_uri; }
$(tls countpanda.com)
}

server {
    listen 80;
    listen [::]:80;
    server_name countpanda.com www.countpanda.com;
    location /.well-known/acme-challenge/ { root $WEBROOT; }
    location / { return 301 https://countpanda.com\$request_uri; }
}
EOF
}

auth_site() { # the same block as auth.marketmantra.tech today, under the new name
cat <<EOF
server {
    server_name auth.marketyantra.com;

    location /.well-known/acme-challenge/ {
        root $WEBROOT;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 60s;
    }

$(tls auth.marketyantra.com)
}

$(acme_only auth.marketyantra.com)
EOF
}

# The app's own screens (frontend/src/App.tsx tabs), the borrower's page and the sign-in return address: the app
# shell answers these, marked noindex. frontend/src/__tests__/nginxRoutes.test.ts keeps this list equal to the app's.
APP_PATHS="todos|transactions|recurring|loans|investments|zakat|plan|accounts|reconcile|budgets|rules|reports|import|instruments|vaults|projects|activity|members|signups|profile|borrower|callback"

notfound_locations() { # $1 = lines to keep from the old "location /" (the security-headers include)
cat <<EOF
    location / {
        try_files \$uri \$uri/ @app;
        add_header Cache-Control "no-cache";
$1
    }

    location @app {
        if (\$uri !~ ^/($APP_PATHS)/?\$) { return 404; }
        add_header X-Robots-Tag "noindex" always;
        add_header Cache-Control "no-cache";
$1
        try_files /index.html =404;
    }

    error_page 404 /404.html;
    location = /404.html {
        internal;
        add_header Cache-Control "no-cache";
$1
    }

    location = /site.webmanifest {
        default_type application/manifest+json;
        add_header Cache-Control "no-cache";
$1
    }
    location = /families { return 301 /ghana/; }
    location = /business { return 301 /family-business/; }
EOF
}

forward_site() { # $1 = old name, $2 = new host, $3 = old certificate name
cat <<EOF
server {
    server_name $1;
    location /.well-known/acme-challenge/ { root $WEBROOT; }
    location / { return 308 https://$2\$request_uri; }
$(tls "$3")
}

server {
    listen 80;
    listen [::]:80;
    server_name $1;
    location /.well-known/acme-challenge/ { root $WEBROOT; }
    location / { return 308 https://$2\$request_uri; }
}
EOF
}

case "${1:-}" in
  prepare)
    [ -f "$BACKUP" ] || { tar -czf "$BACKUP" -C "$(dirname "$NGINX_ETC")" "$(basename "$NGINX_ETC")"; echo "saved nginx settings to $BACKUP"; }
    # 1. port 80 only, so the certificate checks can reach this server
    { acme_only "countpanda.com www.countpanda.com"; } > "$AVAIL/countpanda-com"
    { acme_only "auth.marketyantra.com"; } > "$AVAIL/auth-marketyantra-com"
    ln -sf "$AVAIL/countpanda-com" "$ENABLED/countpanda-com"
    ln -sf "$AVAIL/auth-marketyantra-com" "$ENABLED/auth-marketyantra-com"
    reload
    # 2. certificates (existing Let's Encrypt account; the certbot timer renews them and the hook reloads nginx)
    certbot certonly --webroot -w "$WEBROOT" --cert-name countpanda.com -d countpanda.com -d www.countpanda.com --non-interactive --keep-until-expiring --deploy-hook "systemctl reload nginx"
    certbot certonly --webroot -w "$WEBROOT" --cert-name auth.marketyantra.com -d auth.marketyantra.com --non-interactive --keep-until-expiring --deploy-hook "systemctl reload nginx"
    # 3. the real sites
    countpanda_site > "$AVAIL/countpanda-com"
    auth_site > "$AVAIL/auth-marketyantra-com"
    reload
    echo "done: https://countpanda.com and https://auth.marketyantra.com are served; old addresses unchanged"
    ;;
  forward)
    [ -f "$BACKUP" ] || { echo "run prepare first (no backup found)"; exit 1; }
    for f in worthwise-marketmantra-tech auth-marketmantra-tech; do
      [ -f "$AVAIL/.$f.before-forward" ] || cp "$AVAIL/$f" "$AVAIL/.$f.before-forward"   # first run only: the original site
      cp "$AVAIL/$f" "$AVAIL/.$f.this-run"
    done
    forward_site worthwise.marketmantra.tech countpanda.com worthwise.marketmantra.tech > "$AVAIL/worthwise-marketmantra-tech"
    forward_site auth.marketmantra.tech auth.marketyantra.com auth.marketmantra.tech > "$AVAIL/auth-marketmantra-tech"
    if ! reload; then
      for f in worthwise-marketmantra-tech auth-marketmantra-tech; do mv "$AVAIL/.$f.this-run" "$AVAIL/$f"; done
      echo "nginx test failed: sites put back as they were, nothing reloaded"; exit 1
    fi
    rm -f "$AVAIL/.worthwise-marketmantra-tech.this-run" "$AVAIL/.auth-marketmantra-tech.this-run"
    echo "done: old addresses forward to the new ones"
    ;;
  rollback-forward)
    # undo "forward" only: the old addresses serve the site again, the new addresses stay as they are
    for f in worthwise-marketmantra-tech auth-marketmantra-tech; do
      [ -f "$AVAIL/.$f.before-forward" ] || { echo "nothing to undo: no saved copy of $f"; exit 1; }
    done
    for f in worthwise-marketmantra-tech auth-marketmantra-tech; do cp "$AVAIL/.$f.before-forward" "$AVAIL/$f"; done
    reload
    echo "done: old addresses serve the site again; countpanda.com and auth.marketyantra.com unchanged"
    ;;
  notfound)
    SITE_FILE="$AVAIL/countpanda-com"
    grep -q 'server_name countpanda.com;' "$SITE_FILE" || { echo "run prepare first ($SITE_FILE is not the site)"; exit 1; }
    [ -f "$SITE_FILE.before-notfound" ] || cp "$SITE_FILE" "$SITE_FILE.before-notfound"   # first run only: the original site
    # only the site's own multi-line "location / {" (the www and port-80 blocks have one-line locations ending in })
    OPEN='^[[:space:]]*location / [{][[:space:]]*$'
    [ "$(grep -cE "$OPEN" "$SITE_FILE.before-notfound")" = 1 ] || { echo "expected exactly one multi-line 'location / {' in $SITE_FILE; nothing changed"; exit 1; }
    # keep whatever the old "location /" included (the security headers added by the hardening)
    KEEP=$(awk -v open="$OPEN" '$0 ~ open {f=1;next} f&&/^[[:space:]]*\}/{f=0} f&&/include/{print}' "$SITE_FILE.before-notfound")
    awk -v open="$OPEN" -v block="$(notfound_locations "$KEEP")" '
      $0 ~ open {print block; skip=1; next}
      skip && /^[[:space:]]*\}/ {skip=0; next}
      skip {next}
      {print}' "$SITE_FILE.before-notfound" > "$SITE_FILE"
    if ! reload; then cp "$SITE_FILE.before-notfound" "$SITE_FILE"; echo "nginx test failed: site put back, nothing reloaded"; exit 1; fi
    echo "done: unknown addresses answer 404 with /404.html; app screens answer with the app shell (noindex)"
    ;;
  rollback-notfound)
    SITE_FILE="$AVAIL/countpanda-com"
    [ -f "$SITE_FILE.before-notfound" ] || { echo "nothing to undo: no saved copy"; exit 1; }
    cp "$SITE_FILE.before-notfound" "$SITE_FILE"
    reload
    echo "done: unknown addresses show the home page again"
    ;;
  rollback)
    [ -f "$BACKUP" ] || { echo "no backup at $BACKUP"; exit 1; }
    rm -f "$ENABLED/countpanda-com" "$ENABLED/auth-marketyantra-com"
    tar -xzf "$BACKUP" -C "$(dirname "$NGINX_ETC")"
    reload
    echo "nginx settings restored from $BACKUP (certificates are kept; harmless)"
    ;;
  *)
    echo "usage: sudo bash $0 prepare|forward|rollback-forward|rollback|notfound|rollback-notfound"; exit 1 ;;
esac
