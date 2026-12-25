"""Transaction rules: condition -> action automation, applied on transaction create/import.

Pure (no DB, no I/O) — mirrors app.services.ledger's design so it's independently unit-testable
and reusable from both the API layer and the import pipeline (Phase 4).

Supported condition fields: payee_name, account_id, category_account_id, date, amount, notes,
cleared. Supported operators: is, is_not, contains, does_not_contain, one_of, not_one_of, regex.
Supported action fields: category_account_id, payee_name, notes, cleared, account_id, date, amount.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from app.models.enums import RuleStage

CONDITION_FIELDS = {"payee_name", "account_id", "category_account_id", "date", "amount", "notes", "cleared"}
ACTION_FIELDS = {"category_account_id", "payee_name", "notes", "cleared", "account_id", "date", "amount"}
OPERATORS = {"is", "is_not", "contains", "does_not_contain", "one_of", "not_one_of", "regex"}


PATTERN_MAX = 200
REPEATS_MAX = 2
SUBJECT_MAX = 200
PATTERN_HELP = (
    "this pattern can't be used: keep it under 200 characters, with at most two repeats "
    "(like + or *), no repeat inside another, and no choices (|) inside a repeat"
)


def _pattern_tree():
    try:
        from re import _parser as parser  # Python 3.11+
    except ImportError:  # pragma: no cover
        import sre_parse as parser  # type: ignore[no-redef]
    return parser


def _risky(items, inside_repeat: bool, count: list[int]) -> bool:
    """Walks a parsed pattern looking for the shapes that make backtracking explode."""
    for op, arg in items:
        name = str(op)
        if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            _lo, hi, sub = arg
            if hi > 1:
                if inside_repeat:
                    return True
                count[0] += 1
                if count[0] > REPEATS_MAX:
                    return True
            if _risky(sub, inside_repeat or hi > 1, count):
                return True
        elif name in ("GROUPREF", "GROUPREF_EXISTS"):
            return True
        elif name == "BRANCH":
            if inside_repeat:
                return True
            if any(_risky(b, inside_repeat, count) for b in arg[1]):
                return True
        elif name == "SUBPATTERN":
            if _risky(arg[-1], inside_repeat, count):
                return True
        elif name in ("ASSERT", "ASSERT_NOT", "ATOMIC_GROUP"):
            if _risky(arg[-1], inside_repeat, count):
                return True
    return False


@lru_cache(maxsize=512)
def _compile_safe(pattern: str) -> re.Pattern | None:
    if len(pattern) > PATTERN_MAX:
        return None
    try:
        compiled = re.compile(pattern)
        tree = _pattern_tree().parse(pattern)
    except (re.error, RecursionError, OverflowError):
        return None
    return None if _risky(list(tree), False, [0]) else compiled


def safe_pattern(pattern: Any) -> re.Pattern | None:
    """The compiled pattern when it is short, valid and cannot backtrack badly; None otherwise."""
    return _compile_safe(pattern) if isinstance(pattern, str) else None


class RuleError(ValueError):
    """Raised for a malformed condition/action (bad field/op, or a value of the wrong shape)."""


@dataclass(frozen=True)
class Condition:
    field: str
    op: str
    value: Any

    @classmethod
    def from_dict(cls, data: dict) -> Condition:
        field_name, op, value = data.get("field"), data.get("op"), data.get("value")
        if field_name not in CONDITION_FIELDS:
            raise RuleError(f"unknown condition field: {field_name!r}")
        if op not in OPERATORS:
            raise RuleError(f"unknown operator: {op!r}")
        return cls(field=field_name, op=op, value=value)


@dataclass(frozen=True)
class Action:
    field: str
    value: Any

    @classmethod
    def from_dict(cls, data: dict) -> Action:
        field_name, value = data.get("field"), data.get("value")
        if field_name not in ACTION_FIELDS:
            raise RuleError(f"unknown action field: {field_name!r}")
        return cls(field=field_name, value=value)


@dataclass(frozen=True)
class ParsedRule:
    id: Any
    stage: RuleStage
    conditions: list[Condition] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)

    @classmethod
    def from_orm(cls, rule) -> ParsedRule:
        return cls(
            id=rule.id,
            stage=rule.stage,
            conditions=[Condition.from_dict(c) for c in rule.conditions],
            actions=[Action.from_dict(a) for a in rule.actions],
        )


def _values_match(actual: Any, cond: Condition) -> bool:
    if cond.op == "is":
        return actual == cond.value
    if cond.op == "is_not":
        return actual != cond.value
    if cond.op == "contains":
        return isinstance(actual, str) and isinstance(cond.value, str) and cond.value.lower() in actual.lower()
    if cond.op == "does_not_contain":
        return not (isinstance(actual, str) and isinstance(cond.value, str) and cond.value.lower() in actual.lower())
    if cond.op == "one_of":
        return actual in (cond.value or [])
    if cond.op == "not_one_of":
        return actual not in (cond.value or [])
    if cond.op == "regex":
        pattern = safe_pattern(cond.value)
        return isinstance(actual, str) and pattern is not None and pattern.search(actual[:SUBJECT_MAX]) is not None
    raise RuleError(f"unhandled operator: {cond.op!r}")  # pragma: no cover — guarded by Condition.from_dict


def _matches(draft: dict, rule: ParsedRule) -> bool:
    return all(_values_match(draft.get(c.field), c) for c in rule.conditions)


def _specificity(rule: ParsedRule) -> int:
    """More conditions = more specific. Ties broken by insertion order (stable sort)."""
    return len(rule.conditions)


def apply_rules(draft: dict, rules: list) -> dict:
    """Apply matching, active rules to a transaction draft, most-specific-first within each stage.

    ``draft`` is a plain dict keyed by the condition/action field names above (e.g. ``payee_name``,
    ``account_id``, ``amount``, ...); returns a new dict with actions from matching rules applied.
    Stage order: pre -> default -> post (matches Actual Budget's documented execution order).
    """
    result = dict(draft)
    parsed = [ParsedRule.from_orm(r) for r in rules if r.is_active]

    for stage in (RuleStage.pre, RuleStage.default, RuleStage.post):
        stage_rules = sorted(
            (r for r in parsed if r.stage is stage),
            key=_specificity,
            reverse=True,
        )
        for rule in stage_rules:
            if _matches(result, rule):
                for action in rule.actions:
                    result[action.field] = action.value

    return result
