# Server backups

Nightly copies of the CountPanda (`worthwise`) and authYantra (`authyantra_prod`) databases and CountPanda's
attached files, kept on the server under `/home/worker/backups` (design:
`docs/superpowers/specs/2026-12-26-nightly-backup-design.md`). Everything runs as `worker`; no root.

| Job | When (UTC) | What |
|---|---|---|
| `nightly-backup.sh` | 02:15 daily | dumps, checks each dump can be read, archives attachments, writes `COMPLETE`; then clean-up |
| `check-backup.sh` | 06:00 daily | emails the owner if last night has no `COMPLETE` copy |
| `restore-drill.sh` | 03:30 on the 2nd | restores the newest copy of both databases into `ww_restore_drill` and `ay_restore_drill`, checks them and the attached-files archive, drops them |

Kept: `nightly/YYYYMMDD` for 14 days, `monthly/YYYYMM` (the month's first complete copy, so a failed 1st is covered by the 2nd) for 6 months, and pre-update copies
`/opt/worthwise/backup-YYYYMMDD-*` and `/opt/authyantra/backup-YYYYMMDD-*` for 30 days. Clean-up goes by the date
in the folder name and runs only after a complete night. Never copied: `.env` and the master key (keep your own
offline copy of the key; without it, private amounts and vault items cannot be read from a restored copy).

Failure emails go to the address in `/home/worker/backups/alert-to` through CountPanda's own mailer
(`backend/scripts/backup_alert.py`). The log is `/home/worker/backups/backup.log`.

## Install

    mkdir -p /home/worker/backups/bin && chmod 700 /home/worker/backups
    cp deploy/backup/*.sh deploy/backup/crontab.txt /home/worker/backups/bin/ && chmod 700 /home/worker/backups/bin/*.sh
    echo 'owner@example.com' > /home/worker/backups/alert-to && chmod 600 /home/worker/backups/alert-to
    crontab /home/worker/backups/bin/crontab.txt

## Restore by hand (CountPanda)

Rehearse on a throwaway database first, as `restore-drill.sh` does. Then:

    sudo systemctl stop worthwise-api
    # a safety copy of the database as it is now, so the restore itself can be undone
    sudo -u postgres pg_dump -Fc worthwise > /home/worker/backups/pre-restore-$(date -u +%Y%m%d%H%M).dump
    # -1: one transaction, so an error part-way changes nothing
    pg_restore --clean --if-exists -f - /home/worker/backups/nightly/YYYYMMDD/worthwise.dump \
      | sudo -u postgres psql -1 -v ON_ERROR_STOP=1 -d worthwise
    sudo systemctl start worthwise-api

- `--clean` without `--create` leaves tables a newer migration added. An older copy needs the app code that matches
  its `alembic_version` (from git; pre-update code folders are removed after 30 days).
- Owners are kept (no `--no-owner`): the restored tables must belong to the app's database user.
- Attached files: `tar -xzf .../attachments.tgz -C /opt/worthwise/data`.
- After 30 days without a deploy, the newest pre-update folder (the code and web rollback point) is removed too.

## Turn off

    crontab -r    # removes the worker's whole crontab (it holds only these jobs)

## Tests

    bash deploy/backup/tests/test_nightly_backup.sh
    bash deploy/backup/tests/test_check_and_drill.sh
