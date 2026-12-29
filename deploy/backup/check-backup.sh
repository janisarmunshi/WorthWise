#!/usr/bin/env bash
# Morning check (06:00 UTC from crontab.txt): emails the owner when last night left no complete copy,
# which also catches a nightly job that never ran.
set -uo pipefail
umask 077  # copies hold personal data: only the worker account may read them
ROOT=${BACKUP_ROOT:-/home/worker/backups}
TODAY=${BACKUP_TODAY:-$(date -u +%Y%m%d)}
ALERT=${BACKUP_ALERT:-"$ROOT/bin/alert.sh"}
if [ ! -f "$ROOT/nightly/$TODAY/COMPLETE" ]; then
  mkdir -p "$ROOT" && echo "$(date -u +%FT%TZ) check: no complete copy for $TODAY" >> "$ROOT/backup.log"
  "$ALERT" "CountPanda backup missing" "There is no complete nightly backup for $TODAY. See $ROOT/backup.log on the server." \
    || echo "$(date -u +%FT%TZ) check: the alert could not be sent" >> "$ROOT/backup.log"
  exit 1
fi
exit 0
