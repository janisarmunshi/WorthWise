"""Which rules someone who cannot open every project may see.

Rules belong to the whole household, but a rule like "payee contains Mehta -> Medical" names a payee
or category that may be used only in projects the person can't open. Such a rule is left out for
them (and not run by their statement imports) unless they made it themselves.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from app.services.account_visibility import hidden_account_ids, hidden_payee_names
from app.services.rules import SUBJECT_MAX, safe_pattern

if TYPE_CHECKING:
    from app.api.deps import RequestContext
    from app.models.rule import Rule

ACCOUNT_FIELDS = frozenset({"account_id", "category_account_id"})


def _values(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list | tuple) else [value]


def _ids(value: Any) -> set[uuid.UUID]:
    out = set()
    for v in _values(value):
        try:
            out.add(uuid.UUID(str(v)))
        except ValueError:
            continue
    return out


def _text_hits(op: str, value: Any, names: list[str]) -> bool:
    if op == "regex":
        # A broken pattern matches nothing. A risky one is never run here: it counts as a hit,
        # so the rule stays hidden rather than letting a member's pattern tie up the server.
        try:
            re.compile(str(value))
        except re.error:
            return False
        if safe_pattern(value) is None:
            return True
        pattern = re.compile(str(value), re.IGNORECASE)
        return any(pattern.search(n[:SUBJECT_MAX]) for n in names)
    for v in _values(value):
        if not isinstance(v, str) or not v.strip():
            continue
        t = v.strip().lower()
        if op in ("contains", "does_not_contain"):
            if any(t in n or n in t for n in names):
                return True
        elif t in names:
            return True
    return False


def mentions_hidden(
    conditions: list[dict], actions: list[dict], hidden_accounts: set[uuid.UUID], hidden_names: list[str]
) -> bool:
    """True when a rule names a hidden account, or its payee text could match a hidden payee name."""
    names = [n.strip().lower() for n in hidden_names if n and n.strip()]
    for c in conditions:
        field, value = c.get("field"), c.get("value")
        if field in ACCOUNT_FIELDS and _ids(value) & hidden_accounts:
            return True
        if field == "payee_name" and names and _text_hits(str(c.get("op", "is")), value, names):
            return True
    for a in actions:
        field, value = a.get("field"), a.get("value")
        if field in ACCOUNT_FIELDS and _ids(value) & hidden_accounts:
            return True
        if field == "payee_name" and names and _text_hits("is", value, names):
            return True
    return False


async def visible_rules(ctx: RequestContext, rules: Iterable[Rule]) -> list[Rule]:
    """The rules this caller may see: all of them for anyone who opens every project."""
    rules = list(rules)
    if ctx.accessible_project_ids() is None:
        return rules
    accounts, names = await hidden_account_ids(ctx), await hidden_payee_names(ctx)
    if not accounts and not names:
        return rules
    return [
        r for r in rules
        if r.created_by == ctx.user.id or not mentions_hidden(r.conditions, r.actions, accounts, names)
    ]
