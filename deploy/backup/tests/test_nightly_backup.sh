#!/usr/bin/env bash
# Run: bash deploy/backup/tests/test_nightly_backup.sh
source "$(dirname "$0")/lib.sh"
run() { bash "$SCRIPTS/nightly-backup.sh" >/dev/null 2>&1; }

echo "a normal night"
setup; export BACKUP_TODAY=20270115; run
D="$BACKUP_ROOT/nightly/20270115"
check "both dumps written" '[ -s "$D/worthwise.dump" ] && [ -s "$D/authyantra_prod.dump" ]'
check "attachments archived" 'tar -tzf "$D/attachments.tgz" | grep -q "attachments/h1/file"'
check "marked complete" '[ -f "$D/COMPLETE" ]'
check "no leftovers" '! ls "$D" | grep -q tmp'
check "no alert" '! alerted'
check "dumps were listed" '[ "$(grep -c "pg_restore --list" "$STUB_LOG")" -eq 2 ]'
teardown

echo "the 1st keeps a monthly copy"
setup; export BACKUP_TODAY=20270201; run
check "monthly copy" '[ -f "$BACKUP_ROOT/monthly/202702/COMPLETE" ] && [ -s "$BACKUP_ROOT/monthly/202702/worthwise.dump" ]'
teardown

echo "when the 1st fails, the next good night keeps the monthly copy"
setup; export BACKUP_TODAY=20270201 FAIL_DUMP=worthwise; run; unset FAIL_DUMP
check "no monthly copy from a failed night" '[ ! -d "$BACKUP_ROOT/monthly/202702" ]'
export BACKUP_TODAY=20270202; run
check "the 2nd makes it" '[ -f "$BACKUP_ROOT/monthly/202702/COMPLETE" ] && [ -s "$BACKUP_ROOT/monthly/202702/worthwise.dump" ] && [ -s "$BACKUP_ROOT/monthly/202702/authyantra_prod.dump" ]'
check "no half-made monthly folder left" '! ls -a "$BACKUP_ROOT/monthly" | grep -q partial'
teardown

echo "a later night leaves the month's copy alone"
setup; export BACKUP_TODAY=20270201; run
echo first > "$BACKUP_ROOT/monthly/202702/marker"
export BACKUP_TODAY=20270203; run
check "first copy of the month kept" '[ -f "$BACKUP_ROOT/monthly/202702/marker" ]'
teardown

echo "a monthly folder that never finished is replaced"
setup; mkdir -p "$BACKUP_ROOT/monthly/202702"; echo junk > "$BACKUP_ROOT/monthly/202702/worthwise.dump"
export BACKUP_TODAY=20270205; run
check "replaced with a complete copy" '[ -f "$BACKUP_ROOT/monthly/202702/COMPLETE" ] && grep -q PGDMP "$BACKUP_ROOT/monthly/202702/worthwise.dump"'
teardown

echo "retention"
setup; export BACKUP_TODAY=20270115
for d in 20261231 20270101 20270114 notadate; do mkdir -p "$BACKUP_ROOT/nightly/$d"; done
for m in 202606 202607 202612 odd; do mkdir -p "$BACKUP_ROOT/monthly/$m"; done
for p in backup-20261215-old backup-20261216-edge backup-20270110-new backup-misc; do mkdir -p "$T/opt/worthwise/$p" "$T/opt/authyantra/$p"; done
mkdir -p "$T/opt/worthwise/backend"
run
check "daily older than 14 days removed" '[ ! -d "$BACKUP_ROOT/nightly/20261231" ]'
check "daily 14 days back kept" '[ -d "$BACKUP_ROOT/nightly/20270101" ]'
check "recent daily kept" '[ -d "$BACKUP_ROOT/nightly/20270114" ] && [ -d "$BACKUP_ROOT/nightly/20270115" ]'
check "undated daily folder kept" '[ -d "$BACKUP_ROOT/nightly/notadate" ]'
check "monthly older than 6 months removed" '[ ! -d "$BACKUP_ROOT/monthly/202606" ]'
check "monthly 6 months back kept" '[ -d "$BACKUP_ROOT/monthly/202607" ] && [ -d "$BACKUP_ROOT/monthly/202612" ] && [ -d "$BACKUP_ROOT/monthly/odd" ]'
check "pre-update older than 30 days removed, both places" '[ ! -d "$T/opt/worthwise/backup-20261215-old" ] && [ ! -d "$T/opt/authyantra/backup-20261215-old" ]'
check "pre-update 30 days back kept" '[ -d "$T/opt/worthwise/backup-20261216-edge" ]'
check "recent and undated pre-update kept" '[ -d "$T/opt/worthwise/backup-20270110-new" ] && [ -d "$T/opt/worthwise/backup-misc" ]'
check "other folders untouched" '[ -d "$T/opt/worthwise/backend" ]'
teardown

echo "a failed dump"
setup; export BACKUP_TODAY=20270115 FAIL_DUMP=authyantra_prod; run; code=$?
check "exit is not zero" '[ "$code" -ne 0 ]'
check "not marked complete" '[ ! -f "$BACKUP_ROOT/nightly/20270115/COMPLETE" ]'
check "no half dump left looking whole" '[ ! -f "$BACKUP_ROOT/nightly/20270115/authyantra_prod.dump" ]'
check "alerted" 'grep -q "^ALERT.*authyantra_prod" "$STUB_LOG"'
teardown

echo "a dump that cannot be read"
setup; export BACKUP_TODAY=20270115 BAD_LIST=1; run
check "alerted" 'grep -q "^ALERT.*cannot be read" "$STUB_LOG"'
check "not marked complete" '[ ! -f "$BACKUP_ROOT/nightly/20270115/COMPLETE" ]'
teardown

echo "a failed night never runs retention"
setup; export BACKUP_TODAY=20270115 FAIL_DUMP=worthwise
mkdir -p "$BACKUP_ROOT/nightly/20261201" "$T/opt/worthwise/backup-20261101-x"; run
check "old copies kept when the night failed" '[ -d "$BACKUP_ROOT/nightly/20261201" ] && [ -d "$T/opt/worthwise/backup-20261101-x" ]'
teardown

echo "low disk"
setup; export BACKUP_TODAY=20270115 FREE_KB=1000; run
check "alerted" 'grep -q "^ALERT.*2 GB" "$STUB_LOG"'
check "nothing written" '[ ! -d "$BACKUP_ROOT/nightly/20270115" ]'
teardown

echo "already running"
setup; export BACKUP_TODAY=20270115 LOCKED=1; run; code=$?
check "exits quietly" '[ "$code" -eq 0 ] && ! alerted && [ ! -d "$BACKUP_ROOT/nightly/20270115" ]'
teardown

echo "a failed rerun keeps the night's good copy"
setup; export BACKUP_TODAY=20270115; run
export FAIL_DUMP=worthwise; run
check "good copy still there" '[ -f "$BACKUP_ROOT/nightly/20270115/COMPLETE" ] && [ -s "$BACKUP_ROOT/nightly/20270115/worthwise.dump" ]'
check "no partial folder left looking like a night" '! ls "$BACKUP_ROOT/nightly" | grep -qv "^20270115$\|^\."'
teardown

echo "a malformed date deletes nothing"
setup; mkdir -p "$BACKUP_ROOT/nightly/20270101"; touch "$BACKUP_ROOT/keep"
for bad in ".." "2027011" "2027-01-15" "20270115/../.."; do export BACKUP_TODAY="$bad"; run; code=$?
  check "refused '$bad'" '[ "$code" -ne 0 ]'
done
check "nothing removed" '[ -d "$BACKUP_ROOT/nightly/20270101" ] && [ -f "$BACKUP_ROOT/keep" ]'
teardown

echo "an alert that cannot be sent is written to the log"
setup; export BACKUP_TODAY=20270115 FREE_KB=1000
printf '#!/usr/bin/env bash\necho "the alert could not be sent: refused" >&2\nexit 1\n' > "$T/bin/alert"; run
check "logged" 'grep -q "alert could not be sent" "$BACKUP_ROOT/backup.log"'
teardown

echo "alert.sh passes the mailer's error to the log"
setup; mkdir -p "$T/backend/venv/bin"
printf '#!/usr/bin/env bash\necho "the alert could not be sent: refused" >&2\nexit 1\n' > "$T/backend/venv/bin/python"; chmod +x "$T/backend/venv/bin/python"
BACKUP_BACKEND="$T/backend" bash "$SCRIPTS/alert.sh" "s" "b" >/dev/null 2>&1; code=$?
check "exit not zero" '[ "$code" -ne 0 ]'
check "error in the log" 'grep -q "could not be sent: refused" "$BACKUP_ROOT/backup.log"'
teardown

echo "an optional database (Umami's visit counts) is copied when it exists"
setup; export BACKUP_TODAY=20270115 EXISTING_DBS=umami; run
D="$BACKUP_ROOT/nightly/20270115"
check "umami dump written" '[ -s "$D/umami.dump" ] && grep -q "PGDMP umami" "$D/umami.dump"'
check "complete, no alert" '[ -f "$D/COMPLETE" ] && ! alerted'
teardown

echo "an optional database that does not exist yet is skipped"
setup; export BACKUP_TODAY=20270115; run
D="$BACKUP_ROOT/nightly/20270115"
check "no umami dump" '[ ! -e "$D/umami.dump" ]'
check "the night is still complete, no alert" '[ -f "$D/COMPLETE" ] && ! alerted'
teardown

finish
