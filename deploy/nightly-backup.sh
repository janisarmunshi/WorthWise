#!/usr/bin/env bash
# Nightly database backups for the platform admin: WorthWise and authYantra, kept for 14 days.
# Installed in the deploy user's crontab, e.g.:  15 2 * * *  /opt/backups/nightly-backup.sh
set -euo pipefail
DEST=/opt/backups/nightly
KEEP_DAYS=14
day=$(date -u +%Y%m%d)
mkdir -p "$DEST/$day"
chmod 700 "$DEST" "$DEST/$day"
for db in worthwise authyantra_prod; do
  sudo -n -u postgres pg_dump -Fc "$db" > "$DEST/$day/$db.dump.tmp"
  mv "$DEST/$day/$db.dump.tmp" "$DEST/$day/$db.dump"
done
# drop days older than KEEP_DAYS
find "$DEST" -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP_DAYS" -exec rm -rf {} +
echo "$(date -u +%FT%TZ) backed up: $(du -sh "$DEST/$day" | cut -f1)" >> "$DEST/backup.log"
