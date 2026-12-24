"""The chart of accounts as report rows. Pure.

A heading shows its own figures plus all descendants'. Amounts posted directly to a heading get
their own child row, so nothing is hidden inside a total.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0")


@dataclass
class TreeRow:
    key: str
    account_id: uuid.UUID
    label: str
    depth: int  # 1 = top level
    kind: str  # "account" | "direct"
    values: list[Decimal]
    has_children: bool = False


def _add(a: list[Decimal], b: list[Decimal]) -> list[Decimal]:
    return [x + y for x, y in zip(a, b)]


def build_tree(
    accounts: Iterable,
    own: Mapping[uuid.UUID, list[Decimal]],
    *,
    columns: int,
    depth: int | None = None,
    show_zero: bool = False,
    by_name: bool = False,
) -> list[TreeRow]:
    """Rows in chart (code) order, or name order with ``by_name`` (for people who see no codes:
    code order would give hidden accounts away). ``own`` holds each account's directly posted values."""
    accounts = sorted(accounts, key=(lambda a: (a.name.casefold(), a.code)) if by_name else (lambda a: a.code))
    ids = {a.id for a in accounts}
    children: dict[uuid.UUID | None, list] = {}
    for a in accounts:
        parent = a.parent_account_id if a.parent_account_id in ids else None
        children.setdefault(parent, []).append(a)

    zeros = [ZERO] * columns

    def visit(account, level: int, seen: frozenset) -> tuple[list[Decimal], list[TreeRow]]:
        kids = [c for c in children.get(account.id, []) if c.id not in seen]
        direct = list(own.get(account.id, zeros))
        total = list(direct)
        below: list[TreeRow] = []
        if kids and any(direct):
            below.append(
                TreeRow(
                    key=f"{account.id}:direct",
                    account_id=account.id,
                    label=f"(posted directly to {account.name})",
                    depth=level + 1,
                    kind="direct",
                    values=direct,
                )
            )
        for child in kids:
            child_total, child_rows = visit(child, level + 1, seen | {account.id})
            total = _add(total, child_total)
            below.extend(child_rows)
        visible = bool(below) or any(total) or (show_zero and account.is_active)
        if not visible:
            return total, []
        row = TreeRow(
            key=str(account.id),
            account_id=account.id,
            label=account.name,
            depth=level,
            kind="account",
            values=total,
            has_children=bool(kids),
        )
        return total, [row, *below]

    rows: list[TreeRow] = []
    for root in children.get(None, []):
        rows.extend(visit(root, 1, frozenset())[1])
    if depth is not None:
        rows = [r for r in rows if r.depth <= depth]
    return rows
