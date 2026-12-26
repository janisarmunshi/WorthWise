# Nightly Database Backup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nightly verified copies of both databases and the attachments on the server, with retention, failure emails and a monthly restore drill.

**Architecture:** Bash scripts in `deploy/backup/` installed into the worker's crontab; email through a small Python entry point that reuses `app.services.mailer`. Scripts take their paths and commands from environment variables so a local test can run them against stubs.

**Tech Stack:** bash, cron, pg_dump/pg_restore, flock, Python (existing backend venv).

**Spec:** docs/superpowers/specs/2026-12-26-nightly-backup-design.md

## Global Constraints

- No root: only `sudo -n -u postgres pg_dump|psql` and the worker's crontab. No pg_restore/createdb as postgres: restore drill pipes `pg_restore -f -` (no connection) into `sudo -n -u postgres psql`.
- Never copy `.env` or the master key into any backup; never print secrets.
- Paths: `BACKUP_ROOT=/home/worker/backups`; daily `nightly/YYYYMMDD/`, monthly `monthly/YYYYMM/`; keep 14 days / 6 months; pre-update copies 30 days; minimum free 2 GB.
- Alert address only in `$BACKUP_ROOT/alert-to` on the server.
- Deleting on the server happens only through the retention rules the user approved with this plan.

## Review Focus

1. Retention never removes today's copy, the monthly copies inside 6 months, or a pre-update copy younger than 30 days (test in Task 1).
2. A failed dump leaves no half-written file that looks complete (`.tmp` then rename; folder marked complete only at the end) (test in Task 1).
3. A dump that cannot be listed is a failure and alerts (test in Task 1).
4. The 06:00 check alerts when the night's copy is missing or incomplete (test in Task 2).
5. The restore drill always drops its throwaway database, even on failure (trap) (test in Task 2).

---

### Task 1: Nightly backup script with retention

**Files:**
- Create: `deploy/backup/nightly-backup.sh` (replaces `deploy/nightly-backup.sh`, deleted)
- Create: `backend/app/scripts/backup_alert.py` (`python -m app.scripts.backup_alert "<subject>" "<body>"`, sends to the address in `$BACKUP_ALERT_TO_FILE` via `mailer.send`)
- Test: `deploy/backup/tests/test_nightly_backup.sh` (stubs `sudo`, `pg_dump`, `pg_restore`, `df`, alert command on PATH; fixed `TODAY`)

- [ ] Step 1: Tests: writes both dumps and `attachments.tgz` plus a `COMPLETE` marker; on the 1st also `monthly/YYYYMM`; removes daily folders older than 14 days and monthly older than 6 months, keeps the rest; removes `backup-*` folders older than 30 days only; a failing pg_dump leaves no `COMPLETE` and calls the alert; an unlistable dump calls the alert; less than 2 GB free calls the alert and writes nothing; a second run while locked exits without work.
- [ ] Step 2: Run, expect FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run, expect PASS. Backend: a pytest for `backup_alert` (reads the file, calls mailer.send with subject and body; missing file → exit 1 without sending).
- [ ] Step 5: Commit.

### Task 2: Morning check and monthly restore drill

**Files:**
- Create: `deploy/backup/check-backup.sh`, `deploy/backup/restore-drill.sh`, `deploy/backup/crontab.txt`, `deploy/backup/README.md` (install, restore by hand, roll back)
- Test: `deploy/backup/tests/test_check_and_drill.sh`

- [ ] Step 1: Tests: check alerts when today's folder or its `COMPLETE` is missing, stays quiet when present; drill creates `ww_restore_drill`, pipes the newest dump, checks `alembic_version` and that `transaction` and `account` have rows, drops the database on success and on failure, alerts on failure.
- [ ] Step 2: Run, expect FAIL.
- [ ] Step 3: Implement.
- [ ] Step 4: Run, expect PASS.
- [ ] Step 5: Commit.

### Task 3: Install on the server (after the user's go-ahead to deploy)

- [ ] Copy `deploy/backup/` to `/home/worker/backups/bin/`, write `alert-to` (owner's address, given by the user in chat), install `crontab.txt` with `crontab`.
- [ ] Run the nightly script once by hand; list the folder; run the check (quiet) and the drill (passes, database gone afterwards); send one test alert and have the user confirm it arrived.
- [ ] First retention pass: list which pre-update folders it would remove and show the user before the first real run.
