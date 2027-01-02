"""Model registry. Importing this package registers every table on ``Base.metadata`` so Alembic
autogenerate and ``create_all`` see the full schema.
"""

from app.db.base import Base
from app.models.account import Account, AccountProjectVisibility
from app.models.announcement import Announcement, AnnouncementRead
from app.models.audit_log import AuditLog
from app.models.budget import Budget
from app.models.currency import Currency, ExchangeRate
from app.models.debtor import DebtReminderSettings, Debtor
from app.models.goal import Goal
from app.models.holding import DepositEvent, Holding, HoldingDocument, HoldingPrice, HoldingTrade
from app.models.household import (
    Household,
    HouseholdMember,
    MemberProjectAccess,
    Role,
)
from app.models.instrument import Instrument
from app.models.lending import Lending, LendingDocument, LendingEntry, LendingReminder
from app.models.loan import Loan, LoanInstallment
from app.models.member_invite import MemberInviteAccess
from app.models.nominee import Nominee, NomineeProject
from app.models.payee import Payee, PayeeKnown
from app.models.plan import PlanLine, PlanMonth, PlanOverride
from app.models.project import Project
from app.models.reconciliation import Reconciliation
from app.models.recurring_entry import RecurringEntry
from app.models.reminder import ReminderPref
from app.models.rule import Rule
from app.models.statement_layout import StatementLayout
from app.models.notification import Notification
from app.models.todo import Todo, TodoFolder, TodoPref
from app.models.token_revocation import TokenRevocation
from app.models.transaction import Transaction, TransactionLine
from app.models.transaction_template import TransactionTemplate
from app.models.user import AppUser
from app.models.vault import Vault
from app.models.zakat import ZakatAudit, ZakatCard, ZakatSettings

__all__ = [
    "ZakatAudit",
    "ZakatCard",
    "ZakatSettings",
    "Base",
    "Account",
    "AccountProjectVisibility",
    "Announcement",
    "AnnouncementRead",
    "AuditLog",
    "Budget",
    "PlanLine",
    "PlanMonth",
    "PlanOverride",
    "Currency",
    "ExchangeRate",
    "Household",
    "HouseholdMember",
    "MemberProjectAccess",
    "Role",
    "Project",
    "Instrument",
    "Payee",
    "PayeeKnown",
    "Rule",
    "Transaction",
    "TransactionLine",
    "TransactionTemplate",
    "AppUser",
    "TokenRevocation",
    "Vault",
    "MemberInviteAccess",
    "Nominee",
    "NomineeProject",
    "ReminderPref",
    "HoldingDocument",
    "DepositEvent",
    "Todo",
    "TodoFolder",
    "TodoPref",
    "Lending",
    "LendingEntry",
    "LendingDocument",
    "LendingReminder",
    "Notification",
    "Debtor",
    "DebtReminderSettings",
    "StatementLayout",
]
