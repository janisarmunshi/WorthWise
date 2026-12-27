"""The platform admin's review of statement layouts offered to everyone.

Share makes a separate copy with no organisation (every organisation can pick it) and puts the
offered one back to private; Decline sends a note to its owner; a shared copy can be edited (the
change reaches every card using it) or withdrawn. Reads and writes go through the system role,
granted only INSERT and UPDATE on ``statement_layout``. Each decision is written to the audit log.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api import deps
from app.api.v1.admin_stats import require_product_admin
from app.core.db import system_layout_session, system_session
from app.core.security import TokenClaims
from app.models.audit_log import AuditLog
from app.models.household import Household
from app.models.statement_layout import StatementLayout
from app.schemas.statement_layout import LayoutPatch

router = APIRouter(tags=["admin"])


class AdminLayout(BaseModel):
    id: uuid.UUID
    name: str
    bank: str
    anchors: dict
    status: str
    org_name: str | None = None
    offered_at: datetime | None = None
    admin_note: str | None = None


class DeclineIn(BaseModel):
    note: str = Field(min_length=1, max_length=300)


def _out(layout: StatementLayout, org_name: str | None = None) -> AdminLayout:
    return AdminLayout(
        id=layout.id, name=layout.name, bank=layout.bank, anchors=layout.anchors, status=layout.status,
        org_name=org_name, offered_at=layout.offered_at, admin_note=layout.admin_note,
    )


async def _audit(request: Request, claims: TokenClaims, action: str, layout_id: uuid.UUID) -> None:
    """One audit row per decision, on the request role (audit rows with no organisation are allowed)."""
    async with deps.SessionFactory() as session:
        async with session.begin():
            session.add(AuditLog(
                household_id=None, actor_sub=claims.subject, action=action, method=request.method[:10],
                path=request.url.path[:500], details={"layout_id": str(layout_id)},
            ))


async def _get(session, layout_id: uuid.UUID, want: str) -> StatementLayout:
    layout = (
        await session.execute(select(StatementLayout).where(StatementLayout.id == layout_id).with_for_update())
    ).scalar_one_or_none()
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="layout not found")
    if layout.status != want or (want == "shared") != (layout.household_id is None):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"this layout is not {want}")
    return layout


@router.get("/admin/statement-layouts", response_model=list[AdminLayout])
async def list_layouts(
    status_: Literal["offered", "shared"] = Query("offered", alias="status"),
    _claims: TokenClaims = Depends(require_product_admin),
) -> list[AdminLayout]:
    async with system_session() as session:
        rows = (
            await session.execute(
                select(StatementLayout, Household.name)
                .outerjoin(Household, Household.id == StatementLayout.household_id)
                .where(StatementLayout.status == status_)
                .where(StatementLayout.household_id.is_(None) if status_ == "shared"
                       else StatementLayout.household_id.is_not(None))
                .order_by(StatementLayout.offered_at, StatementLayout.name)
            )
        ).all()
    return [_out(layout, org) for layout, org in rows]


@router.post("/admin/statement-layouts/{layout_id}/share", response_model=AdminLayout)
async def share(
    layout_id: uuid.UUID, request: Request, claims: TokenClaims = Depends(require_product_admin)
) -> AdminLayout:
    now = datetime.now(UTC)
    async with system_layout_session() as session:
        offered = await _get(session, layout_id, "offered")
        copy = StatementLayout(
            id=uuid.uuid4(), household_id=None, name=offered.name, bank=offered.bank, anchors=offered.anchors,
            status="shared", source_id=offered.id, decided_at=now,
        )
        session.add(copy)
        offered.status, offered.offered_at, offered.decided_at, offered.admin_note = "private", None, now, None
        await session.flush()
        out = _out(copy)
    await _audit(request, claims, "layout.share", layout_id)
    return out


@router.post("/admin/statement-layouts/{layout_id}/decline", response_model=AdminLayout)
async def decline(
    layout_id: uuid.UUID, payload: DeclineIn, request: Request, claims: TokenClaims = Depends(require_product_admin)
) -> AdminLayout:
    async with system_layout_session() as session:
        layout = await _get(session, layout_id, "offered")
        layout.status, layout.admin_note, layout.decided_at = "declined", payload.note.strip(), datetime.now(UTC)
        await session.flush()
        out = _out(layout)
    await _audit(request, claims, "layout.decline", layout_id)
    return out


@router.patch("/admin/statement-layouts/{layout_id}", response_model=AdminLayout)
async def edit_shared(
    layout_id: uuid.UUID, payload: LayoutPatch, request: Request, claims: TokenClaims = Depends(require_product_admin)
) -> AdminLayout:
    async with system_layout_session() as session:
        layout = await _get(session, layout_id, "shared")
        if payload.name is not None:
            layout.name = payload.name.strip()
        if payload.bank is not None:
            layout.bank = payload.bank.strip()
        if payload.anchors is not None:
            layout.anchors = {k: a.model_dump() for k, a in payload.anchors.items()}
        await session.flush()
        out = _out(layout)
    await _audit(request, claims, "layout.edit_shared", layout_id)
    return out


@router.post("/admin/statement-layouts/{layout_id}/withdraw", response_model=AdminLayout)
async def withdraw(
    layout_id: uuid.UUID, request: Request, claims: TokenClaims = Depends(require_product_admin)
) -> AdminLayout:
    async with system_layout_session() as session:
        layout = await _get(session, layout_id, "shared")
        layout.status, layout.decided_at = "withdrawn", datetime.now(UTC)
        await session.flush()
        out = _out(layout)
    await _audit(request, claims, "layout.withdraw", layout_id)
    return out
