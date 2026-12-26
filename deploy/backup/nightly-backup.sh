#!/usr/bin/env bash
# Nightly copies of the CountPanda and authYantra databases and CountPanda's attached files, kept on the
# server: 14 days of nightly copies, the copy from the 1st of each month for 6 months, and pre-update copies
# (backup-YYYYMMDD-*) for 30 days. Runs from the worker's crontab (see crontab.txt). No root needed: it
# uses only `sudo -n -u postgres pg_dump`. Never copies .env or the master key.
#
# Clean-up goes by the date in each folder's name and runs only after a complete night; a folder without a
# date in its name is never removed. Every setting below can be changed from the environment for tests.
set -uo pipefail
umask 077  # copies hold personal data: only the worker account may read them

ROOT=${BACKUP_ROOT:-/home/worker/backups}
TODAY=${BACKUP_TODAY:-$(date -u +%Y%m%d)}
ATTACHMENTS=${BACKUP_ATTACHMENTS:-/opt/worthwise/data/attachments}
DBS=${BACKUP_DBS:-"worthwise authyantra_prod"}
PREUPDATE_DIRS=${BACKUP_PREUPDATE_DIRS:-"/opt/worthwise /opt/authyantra"}
ALERT=${BACKUP_ALERT:-"$ROOT/bin/alert.sh"}
KEEP_DAYS=14
KEEP_MONTHS=6
PREUPDATE_DAYS=30
MIN_FREE_KB=$((2 * 1024 * 1024))

log() { mkdir -p "$ROOT" && echo "$(date -u +%FT%TZ) $*" >> "$ROOT/backup.log"; }
fail() {
  log "FAILED: $1"
  "$ALERT" "CountPanda backup failed" "The nightly backup for $TODAY did not finish: $1. Older copies were left in place." || log "alert could not be sent"
  exit 1
}

mkdir -p "$ROOT" && chmod 700 "$ROOT" || { echo "cannot create $ROOT" >&2; exit 1; }
exec 9>"$ROOT/.lock"
if ! flock -n 9; then log "another backup is still running; skipped"; exit 0; fi

free_kb=$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')
[ "${free_kb:-0}" -ge "$MIN_FREE_KB" ] || fail "less than 2 GB free on the disk"

day="$ROOT/nightly/$TODAY"
rm -rf "$day"
mkdir -p "$day" && chmod 700 "$ROOT/nightly" "$day" || fail "cannot create $day"

for db in $DBS; do
  sudo -n -u postgres pg_dump -Fc "$db" > "$day/$db.dump.tmp" || fail "the dump of $db failed"
  pg_restore --list "$day/$db.dump.tmp" > /dev/null 2>&1 || fail "the dump of $db cannot be read"
  mv "$day/$db.dump.tmp" "$day/$db.dump" || fail "cannot save the dump of $db"
done
tar -czf "$day/attachments.tgz.tmp" -C "$(dirname "$ATTACHMENTS")" "$(basename "$ATTACHMENTS")" \
  || fail "the attached files could not be archived"
mv "$day/attachments.tgz.tmp" "$day/attachments.tgz" || fail "cannot save the attached files"
touch "$day/COMPLETE"

if [ "${TODAY:6:2}" = "01" ]; then
  month="$ROOT/monthly/${TODAY:0:6}"
  rm -rf "$month"
  mkdir -p "$month" && chmod 700 "$ROOT/monthly" "$month" && cp -p "$day"/* "$month"/ || fail "the monthly copy could not be made"
fi

# clean-up, only after a complete night
day_cutoff=$(date -u -d "$TODAY -$KEEP_DAYS days" +%Y%m%d)
month_cutoff=$(date -u -d "${TODAY:0:6}01 -$KEEP_MONTHS months" +%Y%m)
pre_cutoff=$(date -u -d "$TODAY -$PREUPDATE_DAYS days" +%Y%m%d)
removed=0
remove() { if rm -rf "$1"; then removed=$((removed + 1)); else log "could not remove $1"; fi; }
for d in "$ROOT"/nightly/*/; do
  name=$(basename "$d")
  [[ $name =~ ^[0-9]{8}$ ]] && [[ $name < $day_cutoff ]] && remove "$d"
done
for d in "$ROOT"/monthly/*/; do
  name=$(basename "$d")
  [[ $name =~ ^[0-9]{6}$ ]] && [[ $name < $month_cutoff ]] && remove "$d"
done
for base in $PREUPDATE_DIRS; do
  for d in "$base"/backup-*/; do
    [ -d "$d" ] || continue
    stamp=$(basename "$d"); stamp=${stamp#backup-}; stamp=${stamp:0:8}
    [[ $stamp =~ ^[0-9]{8}$ ]] && [[ $stamp < $pre_cutoff ]] && remove "$d"
  done
done

log "complete: $(du -sh "$day" | cut -f1) in $day; $removed old folder(s) removed"
exit 0
