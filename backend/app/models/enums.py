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


class RuleStage(enum.StrEnum):
    pre = "pre"
    default = "default"
    post = "post"
