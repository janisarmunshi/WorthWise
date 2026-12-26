#!/usr/bin/env bash
# Run: bash deploy/backup/tests/test_check_and_drill.sh
source "$(dirname "$0")/lib.sh"

# psql stand-in: records SQL, answers the drill's checks, can be told to fail the restore
psql_stub() {
  cat > "$T/bin/psql" <<'P'
#!/usr/bin/env bash
args="$*"
echo "psql $args" >> "$STUB_LOG"
if [[ $args == *"-d ww_restore_drill"* && $args != *"-c"* ]]; then cat > /dev/null; [ -n "${FAIL_RESTORE:-}" ] && exit 3; exit 0; fi
if [[ $args == *"alembic_version"* ]]; then echo "${DRILL_VERSION-0036_advance_entries}"; exit 0; fi
if [[ $args == *"count(*)"* ]]; then echo "${DRILL_ROWS-5}"; exit 0; fi
exit 0
P
  chmod +x "$T/bin/psql"
}

echo "morning check"
setup; export BACKUP_TODAY=20270115
bash "$SCRIPTS/check-backup.sh" >/dev/null 2>&1
check "alerts when the night left nothing" 'grep -q "^ALERT.*20270115" "$STUB_LOG"'
: > "$STUB_LOG"; mkdir -p "$BACKUP_ROOT/nightly/20270115"
bash "$SCRIPTS/check-backup.sh" >/dev/null 2>&1
check "alerts when the copy is incomplete" 'alerted'
: > "$STUB_LOG"; touch "$BACKUP_ROOT/nightly/20270115/COMPLETE"
bash "$SCRIPTS/check-backup.sh" >/dev/null 2>&1
check "quiet when the copy is complete" '! alerted'
teardown

drill_setup() {
  setup; psql_stub
  for d in 20270113 20270114; do mkdir -p "$BACKUP_ROOT/nightly/$d"; echo "PGDMP $d" > "$BACKUP_ROOT/nightly/$d/worthwise.dump"; touch "$BACKUP_ROOT/nightly/$d/COMPLETE"; done
  mkdir -p "$BACKUP_ROOT/nightly/20270115"; echo "PGDMP partial" > "$BACKUP_ROOT/nightly/20270115/worthwise.dump"  # incomplete night
}
drop_count() { grep -c "DROP DATABASE IF EXISTS ww_restore_drill" "$STUB_LOG"; }

echo "restore drill passes"
drill_setup; bash "$SCRIPTS/restore-drill.sh" >/dev/null 2>&1; code=$?
check "exit zero" '[ "$code" -eq 0 ]'
check "restores the newest complete copy" 'grep -q "pg_restore.*20270114/worthwise.dump" "$STUB_LOG"'
check "creates then drops the throwaway database" 'grep -q "CREATE DATABASE ww_restore_drill" "$STUB_LOG" && [ "$(drop_count)" -ge 2 ]'
check "no alert" '! alerted'
check "logged" 'grep -q "restore drill passed" "$BACKUP_ROOT/backup.log"'
teardown

echo "restore drill fails on a broken restore"
drill_setup; export FAIL_RESTORE=1; bash "$SCRIPTS/restore-drill.sh" >/dev/null 2>&1; code=$?
check "exit not zero" '[ "$code" -ne 0 ]'
check "alerted" 'grep -q "^ALERT.*restore" "$STUB_LOG"'
check "throwaway database still dropped" '[ "$(drop_count)" -ge 2 ]'
teardown; unset FAIL_RESTORE

echo "restore drill fails when the copy is empty"
drill_setup; export DRILL_ROWS=0; bash "$SCRIPTS/restore-drill.sh" >/dev/null 2>&1
check "alerted" 'alerted'
teardown; unset DRILL_ROWS

echo "restore drill fails without a migration version"
drill_setup; export DRILL_VERSION=""; bash "$SCRIPTS/restore-drill.sh" >/dev/null 2>&1
check "alerted" 'alerted'
teardown; unset DRILL_VERSION

echo "restore drill with no complete copy"
setup; psql_stub; bash "$SCRIPTS/restore-drill.sh" >/dev/null 2>&1
check "alerted" 'grep -q "^ALERT.*no complete" "$STUB_LOG"'
teardown

echo "morning check records an alert that cannot be sent"
setup; export BACKUP_TODAY=20270115
printf '#!/usr/bin/env bash\nexit 1\n' > "$T/bin/alert"
bash "$SCRIPTS/check-backup.sh" >/dev/null 2>&1
check "logged" 'grep -q "alert could not be sent" "$BACKUP_ROOT/backup.log"'
teardown

finish
