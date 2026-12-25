#!/usr/bin/env bash
# Runs nginx-setup.sh against a scratch nginx folder with fake nginx/systemctl/certbot/id.
#   bash deploy/countpanda/test-nginx-setup.sh     -> prints PASS lines, exits 1 on the first FAIL
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/nginx/sites-available" "$T/nginx/sites-enabled"
for c in nginx systemctl; do printf '#!/bin/sh\nexit 0\n' > "$T/bin/$c"; done
printf '#!/bin/sh\necho "$@" >> "%s/certbot.log"\n' "$T" > "$T/bin/certbot"
printf '#!/bin/sh\necho 0\n' > "$T/bin/id"
chmod +x "$T/bin/"*
echo OLD-WW   > "$T/nginx/sites-available/worthwise-marketmantra-tech"
echo OLD-AUTH > "$T/nginx/sites-available/auth-marketmantra-tech"

run() { PATH="$T/bin:$PATH" NGINX_ETC="$T/nginx" bash "$HERE/nginx-setup.sh" "$1" > "$T/out.log" 2>&1 || { cat "$T/out.log"; return 1; }; }
ok()  { echo "PASS: $1"; }
bad() { echo "FAIL: $1"; exit 1; }
A="$T/nginx/sites-available"; E="$T/nginx/sites-enabled"

run prepare || bad "prepare runs"
[ "$(grep -c -- '--deploy-hook systemctl reload nginx' "$T/certbot.log")" = 2 ] \
  && ok "both certificates reload nginx when renewed" || bad "certbot renewals must reload nginx (--deploy-hook)"
[ -e "$E/countpanda-com" ] && [ -e "$E/auth-marketyantra-com" ] && ok "new sites enabled" || bad "new sites enabled"

run forward || bad "forward runs"
grep -q 'return 308 https://countpanda.com' "$A/worthwise-marketmantra-tech" && ok "old site forwards" || bad "old site forwards"
run forward || bad "forward runs twice"
grep -qx OLD-WW "$A/.worthwise-marketmantra-tech.before-forward" \
  && ok "a second forward keeps the original copy" || bad "a second forward overwrote the original copy"

run rollback-forward || bad "rollback-forward runs"
grep -qx OLD-WW "$A/worthwise-marketmantra-tech" && grep -qx OLD-AUTH "$A/auth-marketmantra-tech" \
  && ok "rollback-forward restores the old sites" || bad "rollback-forward restores the old sites"
grep -q 'server_name countpanda.com;' "$A/countpanda-com" && [ -e "$E/countpanda-com" ] && [ -e "$E/auth-marketyantra-com" ] \
  && ok "rollback-forward keeps the new sites served" || bad "rollback-forward keeps the new sites served"

run rollback || bad "rollback runs"
[ ! -e "$E/countpanda-com" ] && grep -qx OLD-WW "$A/worthwise-marketmantra-tech" \
  && ok "full rollback restores everything" || bad "full rollback restores everything"
echo "all passed"
