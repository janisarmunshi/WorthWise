#!/usr/bin/env bash
# Monthly restore drill (the 2nd, from crontab.txt): restores the newest complete copy of the CountPanda and
# sign-in (authYantra) databases into throwaway databases, checks them and the attached-files archive, and
# always drops the throwaway databases again. Uses only `sudo -n -u postgres psql`;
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
AY=ay_restore_drill
cleanup() { q -c "DROP DATABASE IF EXISTS $DB" > /dev/null 2>&1; q -c "DROP DATABASE IF EXISTS $AY" > /dev/null 2>&1; }
err="$ROOT/.drill-error"

# restore <dump> <database>: into a fresh throwaway database; psql's last error lines go into the log
restore() {
  q -c "CREATE DATABASE $2" > /dev/null || fail "could not create the throwaway database $2"
  if ! pg_restore --no-owner --no-privileges -f - "$1" \
      | sudo -n -u postgres psql -X -q -v ON_ERROR_STOP=1 -d "$2" > /dev/null 2> "$err"; then
    log "psql said: $(tail -n 3 "$err" | tr '\n' ' ')"
    fail "the restore of $1 stopped with an error"
  fi
}
has_rows() {  # has_rows <database> <table> <what the copy is>
  rows=$(q -d "$1" -c "select count(*) from \"$2\"")
  [ "${rows:-0}" -gt 0 ] 2>/dev/null || fail "the restored $3 copy has no rows in $2"
}

latest=""
for d in "$ROOT"/nightly/*/; do
  [[ $(basename "$d") =~ ^[0-9]{8}$ ]] || continue
  [ -f "$d/COMPLETE" ] && [ -s "$d/worthwise.dump" ] && latest="${d%/}"
done
[ -n "$latest" ] || fail "there is no complete copy to restore"
[ -s "$latest/authyantra_prod.dump" ] || fail "$latest has no authyantra_prod.dump (the sign-in database)"

trap 'cleanup; rm -f "$err"' EXIT
cleanup
restore "$latest/worthwise.dump" "$DB"
version=$(q -d "$DB" -c "select version_num from alembic_version")
[ -n "$version" ] || fail "the restored copy has no migration version"
for table in account transaction; do has_rows "$DB" "$table" CountPanda; done

restore "$latest/authyantra_prod.dump" "$AY"
ay_version=$(q -d "$AY" -c "select version_num from alembic_version")
[ -n "$ay_version" ] || fail "the restored sign-in copy (authyantra_prod) has no migration version"
for table in users organizations; do has_rows "$AY" "$table" "sign-in (authyantra_prod)"; done

if [ -f "$latest/attachments.tgz" ]; then
  tar -tzf "$latest/attachments.tgz" > /dev/null 2>&1 || fail "the attached files in $latest/attachments.tgz cannot be read"
fi
log "restore drill passed: $latest at $version; sign-in at $ay_version; attached files readable"
exit 0
