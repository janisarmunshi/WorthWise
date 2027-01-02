"""Row-Level Security policy SQL.

These statements are applied by the initial Alembic migration and by the dev bootstrap script.
``FORCE ROW LEVEL SECURITY`` is used so policies apply even when the app connects as the table
owner (typical in single-role dev setups).

Two GUC helper functions parse the per-request context set in ``app.core.db.set_rls_context``:

    app.current_household  → app_current_household()  (uuid or NULL)
    app.current_user       → app_current_user()       (uuid or NULL)
"""

from __future__ import annotations

# Tenant tables isolated purely by household_id. ``household_member`` is intentionally NOT here —
# it needs a user-aware policy (below) so a user can always discover the households they belong to,
# even before any household is "active" for the request.
#
# This is the full set of household-scoped tables across ALL models, used by the dev bootstrap
# script (which creates every model's table via Base.metadata.create_all before calling
# all_rls_statements()). Individual migrations must NOT call all_rls_statements() directly once
# more than one table-creation migration exists, since a given migration only has a subset of
# these tables available — pass an explicit table list to household_scoped_policy_sql() instead
# (see 0002_add_budget_table for the pattern).
HOUSEHOLD_SCOPED_TABLES = [
    "project",
    "role",
    "account",
    "exchange_rate",
    "transaction",
    "budget",
    "payee",
    "rule",
    "instrument",
    "vault",
    "audit_log",
    "transaction_template",
    "recurring_entry",
    "reconciliation",
    "loan",
    "loan_installment",
    "holding",
    "holding_trade",
    "holding_price",
    "goal",
    "member_invite_access",
    "nominee",
    "nominee_project",
    "reminder_pref",
    "holding_document",
    "lending",
    "lending_entry",
    "lending_document",
    "lending_reminder",
    "deposit_event",
    "todo_folder",
    "todo",
    "todo_pref",
    "payee_known",
    "plan_month",
    "plan_line",
    "plan_override",
    "notification",
    "debtor",
    "debt_reminder_settings",
    "zakat_settings",
    "zakat_card",
    "zakat_audit",
]

# Tables whose ``household_id`` may be NULL (global/system rows) and must stay visible/writable.
NULLABLE_HOUSEHOLD_TABLES = {"exchange_rate", "audit_log"}

GUC_FUNCTIONS = [
    """
    CREATE OR REPLACE FUNCTION app_current_household() RETURNS uuid
    LANGUAGE sql STABLE AS $$
        SELECT NULLIF(current_setting('app.current_household', true), '')::uuid
    $$;
    """,
    """
    CREATE OR REPLACE FUNCTION app_current_user() RETURNS uuid
    LANGUAGE sql STABLE AS $$
        SELECT NULLIF(current_setting('app.current_user', true), '')::uuid
    $$;
    """,
]


def household_scoped_policy_sql(table: str) -> list[str]:
    if table in NULLABLE_HOUSEHOLD_TABLES:
        predicate = "household_id = app_current_household() OR household_id IS NULL"
    else:
        predicate = "household_id = app_current_household()"

    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY;",
        f"DROP POLICY IF EXISTS {table}_isolation ON {table};",
        (
            f"CREATE POLICY {table}_isolation ON {table} "
            f"USING ({predicate}) "
            f"WITH CHECK ({predicate});"
        ),
    ]


# household and member_project_access need membership-aware policies.
SPECIAL_POLICIES = [
    "ALTER TABLE household ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE household FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS household_visibility ON household;",
    (
        "CREATE POLICY household_visibility ON household "
        # The owner must be able to SELECT/RETURNING their household even before a
        # membership row exists (i.e. immediately after INSERT ... RETURNING).
        "USING (owner_user_id = app_current_user() "
        "OR EXISTS (SELECT 1 FROM household_member m "
        "WHERE m.household_id = household.id AND m.user_id = app_current_user())) "
        "WITH CHECK (owner_user_id = app_current_user() "
        "OR EXISTS (SELECT 1 FROM household_member m "
        "WHERE m.household_id = household.id AND m.user_id = app_current_user()));"
    ),
    # household_member: a user always sees their own membership rows (needed to list households
    # before a household is active); within an active household they see all members.
    "ALTER TABLE household_member ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE household_member FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS household_member_visibility ON household_member;",
    (
        "CREATE POLICY household_member_visibility ON household_member "
        "USING (user_id = app_current_user() "
        "OR household_id = app_current_household()) "
        "WITH CHECK (household_id = app_current_household());"
    ),
    "ALTER TABLE member_project_access ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE member_project_access FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS member_project_access_isolation ON member_project_access;",
    (
        "CREATE POLICY member_project_access_isolation ON member_project_access "
        "USING (EXISTS (SELECT 1 FROM household_member m "
        "WHERE m.id = member_project_access.member_id "
        "AND m.household_id = app_current_household()));"
    ),
    # account_project_visibility has no household_id; scope via its parent account.
    "ALTER TABLE account_project_visibility ENABLE ROW LEVEL SECURITY;",
    "ALTER TABLE account_project_visibility FORCE ROW LEVEL SECURITY;",
    "DROP POLICY IF EXISTS account_project_visibility_isolation ON account_project_visibility;",
    (
        "CREATE POLICY account_project_visibility_isolation ON account_project_visibility "
        "USING (EXISTS (SELECT 1 FROM account a "
        "WHERE a.id = account_project_visibility.account_id "
        "AND a.household_id = app_current_household()));"
    ),
]


def statement_layout_policy_sql() -> list[str]:
    """An organisation reads its own layouts and those shared with everyone; it writes only its own.

    Shared copies (no household) are written only by the platform admin's path on the system role.
    """
    own = "household_id = app_current_household()"
    return [
        "ALTER TABLE statement_layout ENABLE ROW LEVEL SECURITY;",
        "ALTER TABLE statement_layout FORCE ROW LEVEL SECURITY;",
        "DROP POLICY IF EXISTS statement_layout_read ON statement_layout;",
        "DROP POLICY IF EXISTS statement_layout_insert ON statement_layout;",
        "DROP POLICY IF EXISTS statement_layout_update ON statement_layout;",
        "DROP POLICY IF EXISTS statement_layout_delete ON statement_layout;",
        f"CREATE POLICY statement_layout_read ON statement_layout FOR SELECT "
        f"USING ({own} OR (household_id IS NULL AND status = 'shared'));",
        f"CREATE POLICY statement_layout_insert ON statement_layout FOR INSERT WITH CHECK ({own});",
        f"CREATE POLICY statement_layout_update ON statement_layout FOR UPDATE USING ({own}) WITH CHECK ({own});",
        f"CREATE POLICY statement_layout_delete ON statement_layout FOR DELETE USING ({own});",
    ]


def all_rls_statements() -> list[str]:
    """Full ordered list of DDL to install GUC helpers + all policies."""
    stmts: list[str] = list(GUC_FUNCTIONS)
    for table in HOUSEHOLD_SCOPED_TABLES:
        stmts.extend(household_scoped_policy_sql(table))
    stmts.extend(SPECIAL_POLICIES)
    stmts.extend(statement_layout_policy_sql())
    return stmts
