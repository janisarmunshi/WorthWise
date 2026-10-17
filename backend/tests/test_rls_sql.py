from app.db.rls import HOUSEHOLD_SCOPED_TABLES, household_scoped_policy_sql

_NULLABLE = "household_id = app_current_household() OR household_id IS NULL"


def test_exchange_rate_sql_unchanged():
    assert household_scoped_policy_sql("exchange_rate") == [
        "ALTER TABLE exchange_rate ENABLE ROW LEVEL SECURITY;",
        "ALTER TABLE exchange_rate FORCE ROW LEVEL SECURITY;",
        "DROP POLICY IF EXISTS exchange_rate_isolation ON exchange_rate;",
        f"CREATE POLICY exchange_rate_isolation ON exchange_rate USING ({_NULLABLE}) WITH CHECK ({_NULLABLE});",
    ]


def test_audit_log_gets_nullable_predicate():
    assert "audit_log" in HOUSEHOLD_SCOPED_TABLES
    assert f"USING ({_NULLABLE})" in household_scoped_policy_sql("audit_log")[3]


def test_plain_table_strict_predicate():
    sql = household_scoped_policy_sql("payee")[3]
    assert "IS NULL" not in sql
