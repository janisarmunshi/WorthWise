#!/usr/bin/env bash
# Nightly copies of the CountPanda and authYantra databases (and Umami's visit counts once installed) and
# CountPanda's attached files, kept on the
# server: 14 days of nightly copies, the first complete copy of each month for 6 months, and pre-update copies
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
OPTIONAL_DBS=${BACKUP_OPTIONAL_DBS:-umami}   # copied only when they exist (umami: visit counts, see deploy/countpanda/umami-setup.sh)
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

[[ $TODAY =~ ^[0-9]{8}$ ]] || { echo "BACKUP_TODAY must be YYYYMMDD, not '$TODAY'" >&2; exit 2; }
mkdir -p "$ROOT" && chmod 700 "$ROOT" || { echo "cannot create $ROOT" >&2; exit 1; }
exec 9>"$ROOT/.lock"
if ! flock -n 9; then log "another backup is still running; skipped"; exit 0; fi

free_kb=$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')
[ "${free_kb:-0}" -ge "$MIN_FREE_KB" ] || fail "less than 2 GB free on the disk"

# built in a hidden folder and renamed at the end, so a failed rerun never removes the night's good copy
day="$ROOT/nightly/$TODAY"
work="$ROOT/nightly/.$TODAY.partial"
rm -rf "$ROOT"/nightly/.[0-9]*.partial
mkdir -p "$work" && chmod 700 "$ROOT/nightly" "$work" || fail "cannot create $work"

present=""
for db in $OPTIONAL_DBS; do
  [[ $db =~ ^[a-z_][a-z0-9_]*$ ]] || fail "optional database name '$db' is not allowed"
  if [ "$(sudo -n -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = '$db'")" = 1 ]; then
    present="$present $db"
  fi
done
for db in $DBS $present; do
  sudo -n -u postgres pg_dump -Fc "$db" > "$work/$db.dump" || fail "the dump of $db failed"
  pg_restore --list "$work/$db.dump" > /dev/null 2>&1 || fail "the dump of $db cannot be read"
done
tar -czf "$work/attachments.tgz" -C "$(dirname "$ATTACHMENTS")" "$(basename "$ATTACHMENTS")" \
  || fail "the attached files could not be archived"
touch "$work/COMPLETE" || fail "cannot mark the copy complete"
rm -rf "$day" && mv "$work" "$day" || fail "cannot put the new copy in place"

# the month's first complete night is its monthly copy, so a failed 1st is covered by the 2nd;
# built aside and renamed, so a half-made copy never looks complete
month="$ROOT/monthly/${TODAY:0:6}"
if [ ! -f "$month/COMPLETE" ]; then
  mwork="$ROOT/monthly/.${TODAY:0:6}.partial"
  rm -rf "$ROOT"/monthly/.[0-9]*.partial
  mkdir -p "$mwork" && chmod 700 "$ROOT/monthly" "$mwork" && cp -p "$day"/* "$mwork"/ \
    && rm -rf "$month" && mv "$mwork" "$month" || fail "the monthly copy could not be made"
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
