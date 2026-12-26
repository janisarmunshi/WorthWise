"""Ledger audit trail: one ``audit_log`` row per transaction action, written in the request's session.

Writing in ``ctx.db`` (not a side session) makes the audit row commit or roll back together with
the change it describes. ``details`` never carries a ``shadow_amount`` nor the full ``amount`` of a
line that has a shadow part: only line counts, account ids and primary amounts (see ``summarize``).
"""

from __future__ import annotations

from typing import Any, Iterable

from app.api.deps import RequestContext
from app.models.audit_log import AuditLog
from app.models.transaction import Transaction

ACTIONS = {"txn.create", "txn.edit", "txn.post", "txn.void", "txn.correct", "txn.reverse", "txn.advance",
           "txn.attachment", "txn.attachment_remove"}


def summarize(lines: Iterable[Any]) -> dict[str, Any]:
    """Shadow-safe summary of lines: count, plus account/direction/primary amount per line."""
    items = list(lines)
    return {
        "line_count": len(items),
        "lines": [
            {
                "account_id": str(ln.account_id),
                "direction": ln.direction.value,
                "primary_amount": str(ln.primary_amount),
            }
            for ln in items
        ],
    }


def _add(ctx: RequestContext, *, action: str, txn_id, details: dict) -> None:
    req = ctx.request
    ctx.db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_sub=ctx.user.auth_subject,
            action=action,
            method=(req.method if req is not None else "INTERNAL")[:10],
            path=(req.url.path if req is not None else "")[:500],
            details=details,
            transaction_id=txn_id,
        )
    )


async def record(ctx: RequestContext, *, action: str, txn: Transaction, details: dict) -> None:
    if action not in ACTIONS:
        raise ValueError(f"unknown audit action: {action}")
    _add(ctx, action=action, txn_id=txn.id, details=details)
    await ctx.db.flush()


async def record_household(ctx: RequestContext, *, action: str, details: dict) -> None:
    _add(ctx, action=action, txn_id=None, details=details)
    await ctx.db.flush()
