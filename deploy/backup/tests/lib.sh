# Shared test helpers: a scratch area with stand-ins for sudo, pg_dump, pg_restore, psql, df, flock and the alert.
set -u
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPTS=$(cd "$HERE/.." && pwd)
FAILS=0
PASSES=0

setup() {
  T=$(mktemp -d)
  export BACKUP_ROOT="$T/root" BACKUP_ATTACHMENTS="$T/data/attachments" BACKUP_PREUPDATE_DIRS="$T/opt/worthwise $T/opt/authyantra"
  export BACKUP_ALERT="$T/bin/alert" STUB_LOG="$T/calls.log" PATH="$T/bin:$PATH"
  mkdir -p "$T/bin" "$BACKUP_ATTACHMENTS/h1" "$T/opt/worthwise" "$T/opt/authyantra"
  echo receipt > "$BACKUP_ATTACHMENTS/h1/file"
  # sudo -n -u postgres <cmd> ...: run <cmd> directly
  printf '#!/usr/bin/env bash\nshift 3\necho "sudo $*" >> "$STUB_LOG"\nexec "$@"\n' > "$T/bin/sudo"
  printf '#!/usr/bin/env bash\necho "pg_dump $*" >> "$STUB_LOG"\n[ -n "${FAIL_DUMP:-}" ] && [ "${!#}" = "$FAIL_DUMP" ] && exit 1\necho "PGDMP ${!#}"\n' > "$T/bin/pg_dump"
  printf '#!/usr/bin/env bash\necho "pg_restore $*" >> "$STUB_LOG"\nfor a; do f="$a"; done\n[ -n "${BAD_LIST:-}" ] && [ "$1" = "--list" ] && exit 1\nif [ "$1" = "--list" ]; then grep -q PGDMP "$f"; else cat "$f"; fi\n' > "$T/bin/pg_restore"
  printf '#!/usr/bin/env bash\necho "Filesystem 1024-blocks Used Available Capacity Mounted"\necho "/dev/x 50000000 1 ${FREE_KB:-9999999} 1%% /"\n' > "$T/bin/df"
  printf '#!/usr/bin/env bash\n[ -n "${LOCKED:-}" ] && exit 1\nexit 0\n' > "$T/bin/flock"
  # psql -tAc "<query naming a database>": prints 1 when a database in EXISTING_DBS is named
  printf '#!/usr/bin/env bash\necho "psql $*" >> "$STUB_LOG"\nfor db in ${EXISTING_DBS:-}; do case "$*" in *"$db"*) echo 1;; esac; done\n' > "$T/bin/psql"
  printf '#!/usr/bin/env bash\necho "ALERT $1 | $2" >> "$STUB_LOG"\n' > "$T/bin/alert"
  chmod +x "$T/bin/"*
  : > "$STUB_LOG"
}
teardown() { rm -rf "$T"; unset BACKUP_TODAY FAIL_DUMP BAD_LIST FREE_KB LOCKED EXISTING_DBS; }

ok() { PASSES=$((PASSES+1)); }
no() { FAILS=$((FAILS+1)); echo "  FAIL: $1"; }
check() { if eval "$2"; then ok; else no "$1"; fi; }
alerted() { grep -q "^ALERT" "$STUB_LOG"; }
finish() { echo "$PASSES passed, $FAILS failed"; [ "$FAILS" -eq 0 ]; }
