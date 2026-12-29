#!/usr/bin/env bash
# alert.sh "<subject>" "<body>": email the owner through CountPanda's own mailer (address in ../alert-to).
ROOT=${BACKUP_ROOT:-/home/worker/backups}
mkdir -p "$ROOT"
cd "${BACKUP_BACKEND:-/opt/worthwise/backend}" || exit 1
BACKUP_ALERT_TO_FILE="$ROOT/alert-to" exec venv/bin/python -m scripts.backup_alert "$1" "$2" 2>>"$ROOT/backup.log"
