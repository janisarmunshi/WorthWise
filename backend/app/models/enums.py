"""Enumerated values shared across models. Stored as Postgres native enums via SQLAlchemy."""

from __future__ import annotations

import enum


class MemberRelationship(enum.StrEnum):
    owner = "owner"
    family = "family"
    collaborator = "collaborator"


class MemberStatus(enum.StrEnum):
    invited = "invited"
    active = "active"
    suspended = "suspended"


class ProjectAccessLevel(enum.StrEnum):
    none = "none"
    viewer = "viewer"
    editor = "editor"
    manager = "manager"


class AccountType(enum.StrEnum):
    asset = "asset"
    liability = "liability"
    equity = "equity"
    income = "income"
    expense = "expense"


class NormalBalance(enum.StrEnum):
    debit = "debit"
    credit = "credit"


class EntryDirection(enum.StrEnum):
    debit = "debit"
    credit = "credit"


class SplitMode(enum.StrEnum):
    none = "none"
    percent = "percent"
    absolute = "absolute"


class TransactionStatus(enum.StrEnum):
    draft = "draft"
    posted = "posted"
    void = "void"


class CarryoverMode(enum.StrEnum):
    """How a category's leftover/overspent balance behaves at month end.

    ``rollover``: the balance (positive or negative) carries into next month as-is.
    ``reset``: overspend is deducted from next month's "to budget" pool instead of leaving the
    category negative; underspend still carries forward (matches Actual Budget's documented rule
    that overspending never silently drains savings).
    """

    rollover = "rollover"
    reset = "reset"


class RuleStage(enum.StrEnum):
    pre = "pre"
    default = "default"
    post = "post"
