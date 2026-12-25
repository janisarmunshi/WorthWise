#!/usr/bin/env bash
# CountPanda web addresses on the VPS. Run as root (sudo), from any folder:
#   sudo bash nginx-setup.sh prepare    # 1. backs up nginx, gets certificates, serves countpanda.com,
#                                       #    www.countpanda.com and auth.marketyantra.com (old addresses untouched)
#   sudo bash nginx-setup.sh forward    # 2. after the switch: old addresses forward (308) to the new ones
#   sudo bash nginx-setup.sh rollback   # puts back the nginx settings saved by "prepare"
# Every step runs "nginx -t" before reloading; on a failed test nothing is reloaded.
set -euo pipefail

AVAIL=/etc/nginx/sites-available
ENABLED=/etc/nginx/sites-enabled
BACKUP=/etc/nginx/backup-countpanda.tgz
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
    [ -f "$BACKUP" ] || { tar --exclude=nginx/backup-countpanda.tgz -czf "$BACKUP" -C /etc nginx; echo "saved nginx settings to $BACKUP"; }
    # 1. port 80 only, so the certificate checks can reach this server
    { acme_only "countpanda.com www.countpanda.com"; } > "$AVAIL/countpanda-com"
    { acme_only "auth.marketyantra.com"; } > "$AVAIL/auth-marketyantra-com"
    ln -sf "$AVAIL/countpanda-com" "$ENABLED/countpanda-com"
    ln -sf "$AVAIL/auth-marketyantra-com" "$ENABLED/auth-marketyantra-com"
    reload
    # 2. certificates (the server's existing Let's Encrypt account is reused; renewals run on the certbot timer)
    certbot certonly --webroot -w "$WEBROOT" --cert-name countpanda.com -d countpanda.com -d www.countpanda.com --non-interactive --keep-until-expiring
    certbot certonly --webroot -w "$WEBROOT" --cert-name auth.marketyantra.com -d auth.marketyantra.com --non-interactive --keep-until-expiring
    # 3. the real sites
    countpanda_site > "$AVAIL/countpanda-com"
    auth_site > "$AVAIL/auth-marketyantra-com"
    reload
    echo "done: https://countpanda.com and https://auth.marketyantra.com are served; old addresses unchanged"
    ;;
  forward)
    [ -f "$BACKUP" ] || { echo "run prepare first (no backup found)"; exit 1; }
    cp "$AVAIL/worthwise-marketmantra-tech" "$AVAIL/.worthwise-marketmantra-tech.before-forward"
    cp "$AVAIL/auth-marketmantra-tech" "$AVAIL/.auth-marketmantra-tech.before-forward"
    forward_site worthwise.marketmantra.tech countpanda.com worthwise.marketmantra.tech > "$AVAIL/worthwise-marketmantra-tech"
    forward_site auth.marketmantra.tech auth.marketyantra.com auth.marketmantra.tech > "$AVAIL/auth-marketmantra-tech"
    if ! reload; then
      mv "$AVAIL/.worthwise-marketmantra-tech.before-forward" "$AVAIL/worthwise-marketmantra-tech"
      mv "$AVAIL/.auth-marketmantra-tech.before-forward" "$AVAIL/auth-marketmantra-tech"
      echo "nginx test failed: old sites put back, nothing reloaded"; exit 1
    fi
    echo "done: old addresses forward to the new ones"
    ;;
  rollback)
    [ -f "$BACKUP" ] || { echo "no backup at $BACKUP"; exit 1; }
    rm -f "$ENABLED/countpanda-com" "$ENABLED/auth-marketyantra-com"
    tar -xzf "$BACKUP" -C /etc
    reload
    echo "nginx settings restored from $BACKUP (certificates are kept; harmless)"
    ;;
  *)
    echo "usage: sudo bash $0 prepare|forward|rollback"; exit 1 ;;
esac
