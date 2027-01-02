#!/usr/bin/env bash
# Umami visit counter for countpanda.com, on this server only. Run as root (sudo), from any folder:
#   sudo bash umami-setup.sh install   # its own database and login, the container (local address only),
#                                      # and nginx passing on /u/script.js and /u/api/send (nothing else)
#   sudo bash umami-setup.sh status
#   sudo bash umami-setup.sh remove    # stops the container and unhooks nginx; keeps the visit counts
#
# The dashboard is never reachable from outside. From your own computer:
#   ssh -L 3002:127.0.0.1:3002 worker@200.97.160.153      then open http://localhost:3002
# First login is admin / umami and Umami makes you choose a new password straight away.
#
# Secrets (database password, APP_SECRET, 2FA key) are generated here, kept in /etc/umami/umami.env
# (root only) and never printed. The image is pulled once and then run by its digest, so it never changes
# by itself; to update, delete /etc/umami/image and run install again (after a backup).
# To delete the visit counts as well (cannot be undone): sudo -u postgres dropdb umami
set -euo pipefail

NGINX_ETC=${NGINX_ETC:-/etc/nginx}        # overridable only so the test can use scratch folders
CONF_DIR=${UMAMI_CONF_DIR:-/etc/umami}
SITE=$NGINX_ETC/sites-available/countpanda-com
SNIPPET=$NGINX_ETC/snippets/umami-countpanda.conf
ENV_FILE=$CONF_DIR/umami.env
IMAGE_FILE=$CONF_DIR/image
IMAGE=ghcr.io/umami-software/umami:latest
NAME=umami
PORT=3002

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }

reload() { nginx -t && systemctl reload nginx && echo "nginx reloaded"; }
pg() { sudo -u postgres psql -v ON_ERROR_STOP=1 -qtA "$@"; }

snippet() {
cat <<'EOF'
# Umami visit counter (deploy/countpanda/umami-setup.sh). Only the script and the visit reports are passed
# on; the dashboard stays on the server (SSH tunnel only).
location = /u/script.js {
    proxy_pass http://127.0.0.1:3002/script.js;
    proxy_set_header Host $host;
    expires 1d;
}
location = /u/api/send {
    proxy_pass http://127.0.0.1:3002/api/send;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 64k;
}
location ^~ /u/ { return 404; }
EOF
}

secrets() {
  mkdir -p "$CONF_DIR" && chmod 700 "$CONF_DIR"
  [ -f "$ENV_FILE" ] && return 0
  ( umask 077
    {
      echo "DATABASE_URL=postgresql://umami:$(openssl rand -hex 24)@127.0.0.1:5432/umami"
      echo "APP_SECRET=$(openssl rand -hex 32)"
      echo "TWO_FACTOR_ENCRYPTION_KEY=$(openssl rand -hex 32)"
      echo "HOSTNAME=127.0.0.1"
      echo "PORT=$PORT"
      echo "DISABLE_TELEMETRY=1"
      echo "DISABLE_UPDATES=1"
    } > "$ENV_FILE" )
  chmod 600 "$ENV_FILE"
  echo "secrets created in $ENV_FILE (root only)"
}

database() { # its own login and database; no rights on CountPanda's or authYantra's
  local pw
  pw=$(sed -n 's#^DATABASE_URL=postgresql://umami:\([0-9a-f]*\)@.*#\1#p' "$ENV_FILE")
  [ -n "$pw" ] || { echo "no database password in $ENV_FILE"; exit 1; }
  if [ "$(pg -c "SELECT 1 FROM pg_roles WHERE rolname = 'umami'" < /dev/null)" != 1 ]; then
    pg <<SQL   # the password goes in on stdin, never on a command line
CREATE ROLE umami LOGIN PASSWORD '$pw';
SQL
    echo "database login umami created"
  fi
  if [ "$(pg -c "SELECT 1 FROM pg_database WHERE datname = 'umami'" < /dev/null)" != 1 ]; then
    pg -c "CREATE DATABASE umami OWNER umami" < /dev/null
    echo "database umami created"
  fi
}

container() {
  if [ ! -s "$IMAGE_FILE" ]; then
    docker pull -q "$IMAGE" > /dev/null
    docker inspect --format '{{index .RepoDigests 0}}' "$IMAGE" > "$IMAGE_FILE"
  fi
  local pinned
  pinned=$(cat "$IMAGE_FILE")
  docker rm -f "$NAME" > /dev/null 2>&1 || true
  docker run -d --name "$NAME" --restart unless-stopped --network host --memory 512m --env-file "$ENV_FILE" "$pinned" > /dev/null
  for _ in $(seq 1 60); do curl -sf -o /dev/null "http://127.0.0.1:$PORT/script.js" && break; sleep 2; done
  curl -sf -o /dev/null "http://127.0.0.1:$PORT/script.js" || { echo "Umami did not start; see: docker logs $NAME"; exit 1; }
  if ss -ltn | awk 'NR>1{print $4}' | grep -Eq "^(0\.0\.0\.0|\[::\]|\*):$PORT$" \
     || ! ss -ltn | awk 'NR>1{print $4}' | grep -q "^127\.0\.0\.1:$PORT$"; then
    docker rm -f "$NAME" > /dev/null 2>&1 || true
    echo "Umami is not listening on 127.0.0.1:$PORT only; stopped it, nginx unchanged"; exit 1
  fi
  echo "Umami running ($pinned), local address only"
}

hook_nginx() {
  grep -q 'server_name countpanda.com;' "$SITE" || { echo "$SITE is not the countpanda.com site; nginx unchanged"; exit 1; }
  snippet > "$SNIPPET"
  if ! grep -q 'include .*umami-countpanda.conf;' "$SITE"; then
    cp "$SITE" "$SITE.before-umami"
    awk -v inc="    include $SNIPPET;" '!done && /server_name countpanda.com;/ {print; print inc; done=1; next} {print}' \
      "$SITE.before-umami" > "$SITE"
  fi
  if ! reload; then
    sed -i '\#include .*umami-countpanda.conf;#d' "$SITE"
    rm -f "$SNIPPET"
    echo "nginx test failed: site put back, nothing reloaded"; exit 1
  fi
}

case "${1:-}" in
  install)
    secrets
    database
    container
    hook_nginx
    echo "done: https://countpanda.com/u/script.js is served; dashboard via the SSH tunnel (see the top of this file)"
    ;;
  status)
    docker ps --filter "name=^$NAME$" --format '{{.Names}} {{.Status}}'
    curl -sf -o /dev/null "http://127.0.0.1:$PORT/script.js" && echo "answers on 127.0.0.1:$PORT" || echo "not answering"
    grep -q 'include .*umami-countpanda.conf;' "$SITE" && echo "nginx passes /u/script.js and /u/api/send" || echo "nginx not hooked up"
    ;;
  remove)
    docker rm -f "$NAME" > /dev/null 2>&1 || true
    if grep -q 'include .*umami-countpanda.conf;' "$SITE"; then
      sed -i '\#include .*umami-countpanda.conf;#d' "$SITE"
    fi
    rm -f "$SNIPPET"
    reload
    echo "done: Umami stopped and unhooked; visit counts kept in the umami database"
    ;;
  *)
    echo "usage: sudo bash $0 install|status|remove"; exit 1 ;;
esac
