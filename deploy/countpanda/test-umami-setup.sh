#!/usr/bin/env bash
# Runs umami-setup.sh against scratch folders with fake nginx/systemctl/docker/curl/ss/sudo/id.
#   bash deploy/countpanda/test-umami-setup.sh     -> prints PASS lines, exits 1 on the first FAIL
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/nginx/sites-available" "$T/nginx/snippets"
L="$T/calls.log"; : > "$L"
printf '#!/bin/sh\necho "nginx $*" >> "%s"\n[ -f "%s/nginx-broken" ] && exit 1\nexit 0\n' "$L" "$T" > "$T/bin/nginx"
printf '#!/bin/sh\necho "systemctl $*" >> "%s"\n' "$L" > "$T/bin/systemctl"
printf '#!/bin/sh\necho 0\n' > "$T/bin/id"
# docker: pull, inspect (prints a pinned digest), rm, run, ps
printf '#!/bin/sh\necho "docker $*" >> "%s"\ncase "$1" in inspect) echo "ghcr.io/umami-software/umami@sha256:abc123";; ps) echo "umami Up";; esac\nexit 0\n' "$L" > "$T/bin/docker"
printf '#!/bin/sh\necho "curl $*" >> "%s"\nexit 0\n' "$L" > "$T/bin/curl"
printf '#!/bin/sh\necho "State Recv-Q Send-Q Local"\n[ -f "%s/listen-all" ] && echo "LISTEN 0 511 0.0.0.0:3002 *" || echo "LISTEN 0 511 127.0.0.1:3002 0.0.0.0:*"\n' "$T" > "$T/bin/ss"
# sudo -u postgres psql ...: log the command line and stdin; answer "1" to existence checks once created
printf '#!/bin/sh\nshift 2\nin=$(cat 2>/dev/null)\necho "sudo $* <<<$in" >> "%s"\ncase "$*$in" in *"CREATE ROLE"*) touch "%s/role";; *"CREATE DATABASE"*) touch "%s/db";; esac\ncase "$*" in *"pg_roles"*) [ -f "%s/role" ] && echo 1;; *"pg_database"*) [ -f "%s/db" ] && echo 1;; esac\nexit 0\n' "$L" "$T" "$T" "$T" "$T" > "$T/bin/sudo"
chmod +x "$T/bin/"*

SITE="$T/nginx/sites-available/countpanda-com"
cat > "$SITE" <<'EOF'
server {
    server_name countpanda.com;
    root /var/www/worthwise;
    location / {
        try_files $uri $uri/ @app;
    }
}

server {
    server_name www.countpanda.com;
    location / { return 308 https://countpanda.com$request_uri; }
}

server {
    listen 80;
    server_name countpanda.com www.countpanda.com;
    location / { return 301 https://countpanda.com$request_uri; }
}
EOF
ORIGINAL=$(cat "$SITE")

run() { PATH="$T/bin:$PATH" NGINX_ETC="$T/nginx" UMAMI_CONF_DIR="$T/etc-umami" bash "$HERE/umami-setup.sh" "$1" > "$T/out.log" 2>&1; }
ok()  { echo "PASS: $1"; }
bad() { echo "FAIL: $1"; cat "$T/out.log"; exit 1; }
SN="$T/nginx/snippets/umami-countpanda.conf"
ENVF="$T/etc-umami/umami.env"

run install || bad "install runs"
[ "$(grep -c 'include .*umami-countpanda.conf;' "$SITE")" = 1 ] && ok "the site includes the snippet once" || bad "one include"
awk '/server_name countpanda.com;/{f=1} f&&/umami-countpanda/{print "yes"; exit} /^}/{f=0}' "$SITE" | grep -q yes \
  && ok "the include is in the main countpanda.com block" || bad "include must sit in the main block"
grep -q 'location = /u/script.js' "$SN" && grep -q 'location = /u/api/send' "$SN" && grep -q 'location ^~ /u/ { return 404; }' "$SN" \
  && ok "only the script and the visit reports are passed on; the rest of /u/ is 404" || bad "snippet locations"
! grep -q 'proxy_pass http://127.0.0.1:3002/;' "$SN" && ok "the dashboard is not proxied" || bad "the dashboard must not be proxied"
grep -q 'proxy_set_header X-Forwarded-For $remote_addr;' "$SN" \
  && ok "the visitor address is set by nginx, not taken from the request" || bad "X-Forwarded-For must be \$remote_addr"
if [ "$(uname -o 2>/dev/null)" = Msys ]; then echo "SKIP: file modes (Windows cannot hold them; checked on the server)"
else [ "$(stat -c %a "$ENVF")" = 600 ] && [ "$(stat -c %a "$T/etc-umami")" = 700 ] && ok "secrets file readable by root only" || bad "secrets file permissions"; fi
grep -q '^APP_SECRET=[0-9a-f]\{64\}$' "$ENVF" && grep -q '^DATABASE_URL=postgresql://umami:[0-9a-f]*@127.0.0.1:5432/umami$' "$ENVF" \
  && grep -q '^HOSTNAME=127.0.0.1$' "$ENVF" && grep -q '^PORT=3002$' "$ENVF" && ok "secrets generated; local address only" || bad "env file contents"
PW=$(sed -n 's#^DATABASE_URL=postgresql://umami:\([^@]*\)@.*#\1#p' "$ENVF")
! grep -q "$PW" "$T/out.log" && ! grep "^sudo" "$L" | sed 's/<<<.*//' | grep -q "$PW" && grep -q "PASSWORD '$PW'" "$L" \
  && ok "the database password is never printed or put on a command line" || bad "password leaked"
grep -q 'docker run -d --name umami --restart unless-stopped --network host --memory 512m --env-file' "$L" \
  && grep -q 'umami@sha256:abc123' "$L" && ok "container runs the pinned image, memory capped" || bad "docker run"
[ "$(cat "$T/etc-umami/image")" = "ghcr.io/umami-software/umami@sha256:abc123" ] && ok "image digest recorded" || bad "image digest"

cp "$ENVF" "$T/env-before"
run install || bad "install runs twice"
[ "$(grep -c 'include .*umami-countpanda.conf;' "$SITE")" = 1 ] && ok "a second install adds no second include" || bad "second include"
cmp -s "$ENVF" "$T/env-before" && ok "a second install keeps the same secrets" || bad "secrets changed on rerun"
[ "$(grep -c 'CREATE ROLE' "$L")" = 1 ] && [ "$(grep -c 'CREATE DATABASE' "$L")" = 1 ] && ok "role and database made once" || bad "role/db made twice"

run remove || bad "remove runs"
[ "$(cat "$SITE")" = "$ORIGINAL" ] && [ ! -e "$SN" ] && ok "remove unhooks nginx exactly" || bad "remove must restore the site"
grep -q 'docker rm -f umami' "$L" && ! grep -q 'DROP DATABASE' "$L" && ok "remove stops Umami and keeps the visit counts" || bad "remove"

touch "$T/listen-all"
run install && bad "must refuse when Umami listens on every address"
grep -q 'not listening on 127.0.0.1:3002 only' "$T/out.log" && [ "$(cat "$SITE")" = "$ORIGINAL" ] \
  && ok "refuses and leaves nginx alone when Umami is reachable from outside" || bad "listen-all check"
rm -f "$T/listen-all"

touch "$T/nginx-broken"
run install && bad "must fail when nginx -t fails"
[ "$(cat "$SITE")" = "$ORIGINAL" ] && [ ! -e "$SN" ] && ok "a failed nginx test puts the site back" || bad "nginx failure rollback"
echo "all passed"
