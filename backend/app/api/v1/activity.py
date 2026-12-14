"""Activity log: who did what, newest first. Members see changes to the entries of the projects
they can open; owners and admins see everything the log holds (vault use, support access)."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import RequestContext, require_household
from app.models.audit_log import AuditLog
from app.models.transaction import Transaction

router = APIRouter(tags=["activity"])


class ActivityRow(BaseModel):
    id: uuid.UUID
    at: datetime
    actor: str
    action: str
    transaction_id: uuid.UUID | None
    details: dict | None


@router.get("/activity", response_model=list[ActivityRow])
async def activity(
    action: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: RequestContext = Depends(require_household),
) -> list[ActivityRow]:
    stmt = select(AuditLog).where(AuditLog.household_id == ctx.household_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if ctx.nominee or ctx.member is None or ctx.member.org_role != "owner":
        # changes to nominees name the people an owner chose; they are the owner's to see
        stmt = stmt.where(~AuditLog.action.startswith("nominee."))
    accessible = ctx.accessible_project_ids()
    if accessible is not None:
        # a restricted member sees ledger changes in their projects, nothing else
        stmt = stmt.where(
            AuditLog.transaction_id.in_(select(Transaction.id).where(Transaction.project_id.in_(accessible)))
        )
    rows = (await ctx.db.execute(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id).limit(limit).offset(offset))).scalars().all()
    return [
        ActivityRow(id=r.id, at=r.created_at, actor=r.actor_sub, action=r.action, transaction_id=r.transaction_id, details=r.details)
        for r in rows
    ]
