#!/usr/bin/env bash
# Monthly restore drill (the 2nd, from crontab.txt): restores the newest complete CountPanda copy into a
# throwaway database, checks it, and always drops it again. Uses only `sudo -n -u postgres psql`;
# pg_restore runs as the worker and writes SQL, touching no database itself.
set -uo pipefail
umask 077  # copies hold personal data: only the worker account may read them
ROOT=${BACKUP_ROOT:-/home/worker/backups}
ALERT=${BACKUP_ALERT:-"$ROOT/bin/alert.sh"}
DB=ww_restore_drill

log() { mkdir -p "$ROOT" && echo "$(date -u +%FT%TZ) $*" >> "$ROOT/backup.log"; }
fail() {
  log "restore drill FAILED: $1"
  "$ALERT" "CountPanda restore drill failed" "The monthly restore drill failed: $1. The backups may not be usable; see $ROOT/backup.log on the server." || log "alert could not be sent"
  exit 1
}
q() { sudo -n -u postgres psql -X -q -tA "$@"; }
cleanup() { q -c "DROP DATABASE IF EXISTS $DB" > /dev/null 2>&1; }

latest=""
for d in "$ROOT"/nightly/*/; do
  [ -f "$d/COMPLETE" ] && [ -s "$d/worthwise.dump" ] && latest="${d%/}"
done
[ -n "$latest" ] || fail "there is no complete copy to restore"

trap cleanup EXIT
cleanup
q -c "CREATE DATABASE $DB" > /dev/null || fail "could not create the throwaway database"
pg_restore --no-owner --no-privileges -f - "$latest/worthwise.dump" \
  | sudo -n -u postgres psql -X -q -v ON_ERROR_STOP=1 -d "$DB" > /dev/null 2>&1 \
  || fail "the restore of $latest/worthwise.dump stopped with an error"
version=$(q -d "$DB" -c "select version_num from alembic_version")
[ -n "$version" ] || fail "the restored copy has no migration version"
for table in account transaction; do
  rows=$(q -d "$DB" -c "select count(*) from \"$table\"")
  [ "${rows:-0}" -gt 0 ] 2>/dev/null || fail "the restored copy has no rows in $table"
done
log "restore drill passed: $latest at $version"
exit 0
