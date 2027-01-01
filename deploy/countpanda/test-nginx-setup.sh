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

# the hardening later added a security-headers include inside "location /": notfound must keep it
sed -i 's|        add_header Cache-Control "no-cache";|        add_header Cache-Control "no-cache";\n        include /etc/nginx/snippets/security-headers.conf;|' "$A/countpanda-com"
run notfound || bad "notfound runs"
S="$A/countpanda-com"
grep -q 'try_files \$uri \$uri/ @app;' "$S" && ! grep -q 'try_files \$uri \$uri/ /index.html;' "$S" \
  && ok "unknown addresses no longer fall back to the home page" || bad "location / must send unknown addresses to @app"
[ "$(grep -c 'include /etc/nginx/snippets/security-headers.conf;' "$S")" = 4 ] \
  && ok "the security headers stay on the pages, the app shell, the 404 page and the manifest" || bad "security-headers include must appear in location /, @app, 404.html and the manifest"
grep -q 'error_page 404 /404.html;' "$S" && grep -q 'X-Robots-Tag "noindex" always' "$S" \
  && ok "404 page and noindex on the app shell" || bad "404 page and noindex on the app shell"
grep -q 'location /api/ {' "$S" && grep -q 'location /assets/ {' "$S" && grep -q 'server_name www.countpanda.com;' "$S" \
  && ok "the API, assets and www blocks are untouched" || bad "other blocks must be untouched"
[ "$(grep -c 'location @app' "$S")" = 1 ] && ok "one @app block" || bad "one @app block"
run notfound || bad "notfound runs twice"
grep -q 'include /etc/nginx/snippets/security-headers.conf;' "$S.before-notfound" && ! grep -q '@app' "$S.before-notfound" \
  && ok "a second notfound keeps the original copy" || bad "a second notfound overwrote the original copy"
run rollback-notfound || bad "rollback-notfound runs"
grep -q 'try_files \$uri \$uri/ /index.html;' "$S" && ! grep -q '@app' "$S" \
  && ok "rollback-notfound restores the old fallback" || bad "rollback-notfound restores the old fallback"

run rollback || bad "rollback runs"
[ ! -e "$E/countpanda-com" ] && grep -qx OLD-WW "$A/worthwise-marketmantra-tech" \
  && ok "full rollback restores everything" || bad "full rollback restores everything"
echo "all passed"
