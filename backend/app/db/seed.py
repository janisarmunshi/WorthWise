"""Seed data: the default "Personal" chart-of-accounts template applied to new households.

Each entry is ``(code, name, type, normal_balance, parent_code)``. Codes follow a simple numeric
convention (1xxx assets, 2xxx liabilities, 3xxx equity, 4xxx income, 5xxx expense).
"""

from __future__ import annotations

from app.models.enums import AccountType, NormalBalance

D = NormalBalance.debit
C = NormalBalance.credit

# (code, name, type, normal_balance, parent_code)
PERSONAL_COA_TEMPLATE: list[tuple[str, str, AccountType, NormalBalance, str | None]] = [
    # --- Assets (debit-normal) ---
    ("1000", "Assets", AccountType.asset, D, None),
    ("1100", "Cash & Bank", AccountType.asset, D, "1000"),
    ("1110", "Cash on Hand", AccountType.asset, D, "1100"),
    ("1120", "Bank Accounts", AccountType.asset, D, "1100"),
    ("1200", "Investments", AccountType.asset, D, "1000"),
    ("1300", "Receivables", AccountType.asset, D, "1000"),
    ("1400", "Fixed Assets", AccountType.asset, D, "1000"),
    # --- Liabilities (credit-normal) ---
    ("2000", "Liabilities", AccountType.liability, C, None),
    ("2100", "Credit Cards", AccountType.liability, C, "2000"),
    ("2200", "Loans", AccountType.liability, C, "2000"),
    ("2300", "Payables", AccountType.liability, C, "2000"),
    # --- Equity (credit-normal) ---
    ("3000", "Equity", AccountType.equity, C, None),
    ("3100", "Opening Balance", AccountType.equity, C, "3000"),
    ("3200", "Retained Earnings", AccountType.equity, C, "3000"),
    # --- Income (credit-normal) ---
    ("4000", "Income", AccountType.income, C, None),
    ("4100", "Salary", AccountType.income, C, "4000"),
    ("4200", "Business Income", AccountType.income, C, "4000"),
    ("4300", "Investment Income", AccountType.income, C, "4000"),
    ("4400", "Other Income", AccountType.income, C, "4000"),
    # --- Expense (debit-normal) ---
    ("5000", "Expenses", AccountType.expense, D, None),
    ("5100", "Housing", AccountType.expense, D, "5000"),
    ("5200", "Utilities", AccountType.expense, D, "5000"),
    ("5300", "Food & Groceries", AccountType.expense, D, "5000"),
    ("5400", "Transport", AccountType.expense, D, "5000"),
    ("5500", "Subscriptions", AccountType.expense, D, "5000"),
    ("5600", "Healthcare", AccountType.expense, D, "5000"),
    ("5700", "Loan Interest", AccountType.expense, D, "5000"),
    ("5900", "Miscellaneous", AccountType.expense, D, "5000"),
]

# Minimal ISO 4217 seed; extend or load a full catalog as needed.
# (code, name, symbol, decimals)
CURRENCY_SEED: list[tuple[str, str, str, int]] = [
    ("INR", "Indian Rupee", "₹", 2),
    ("USD", "US Dollar", "$", 2),
    ("EUR", "Euro", "€", 2),
    ("GBP", "Pound Sterling", "£", 2),
    ("AED", "UAE Dirham", "د.إ", 2),
    ("SGD", "Singapore Dollar", "S$", 2),
    ("JPY", "Japanese Yen", "¥", 0),
]

# Default household roles seeded on creation. (name, is_system, permissions)
DEFAULT_ROLES: list[tuple[str, bool, list[str]]] = [
    (
        "Owner",
        True,
        [
            "project.manage",
            "transaction.create",
            "transaction.view_shadow",
            "instrument.manage",
            "vault.read",
            "budget.manage",
            "report.view",
            "member.manage",
        ],
    ),
    (
        "Editor",
        True,
        ["transaction.create", "instrument.manage", "report.view"],
    ),
    (
        "Viewer",
        True,
        ["report.view"],
    ),
]
