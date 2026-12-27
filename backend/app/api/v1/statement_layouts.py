"""Statement layouts an organisation teaches, edits, offers to everyone and picks for its cards.

People who manage accounts teach, edit, delete and offer; anyone who imports may pick a layout for a
preview. An organisation reads its own layouts and those shared with everyone (Row-Level Security),
and writes only its own.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_, select

from app.api.deps import RequestContext, require_permission
from app.models.statement_layout import StatementLayout
from app.schemas.statement_layout import (
    CheckIn, CheckOut, LayoutIn, LayoutPatch, LayoutRead, LineIn, OtherLine, PieceOut, SuggestedLayout, Totals,
)
from app.services import statement_layouts as layouts
from app.services.import_pdf import Piece, PrintedLine

router = APIRouter(tags=["import"])

MANAGE = "account.manage"


def anchors_of(layout: StatementLayout) -> dict[str, layouts.Anchor]:
    return {k: layouts.Anchor.from_dict(v) for k, v in (layout.anchors or {}).items() if k in layouts.FIGURES}


def read(ctx: RequestContext, layout: StatementLayout) -> LayoutRead:
    return LayoutRead(
        id=layout.id, name=layout.name, bank=layout.bank, status=layout.status,
        own=layout.household_id == ctx.household_id, anchors=layout.anchors, admin_note=layout.admin_note,
    )


async def usable(ctx: RequestContext) -> list[StatementLayout]:
    """The organisation's own layouts and those shared with everyone, own first, then by name."""
    rows = (
        await ctx.db.execute(
            select(StatementLayout).where(
                StatementLayout.status != "withdrawn",
                or_(StatementLayout.household_id == ctx.household_id, StatementLayout.household_id.is_(None)),
            )
        )
    ).scalars().all()
    return sorted(rows, key=lambda l: (l.household_id != ctx.household_id, l.name.lower(), str(l.id)))


async def find_usable(ctx: RequestContext, layout_id: uuid.UUID) -> StatementLayout | None:
    return next((l for l in await usable(ctx) if l.id == layout_id), None)


async def _own(ctx: RequestContext, layout_id: uuid.UUID) -> StatementLayout:
    layout = (
        await ctx.db.execute(
            select(StatementLayout).where(
                StatementLayout.id == layout_id, StatementLayout.household_id == ctx.household_id
            )
        )
    ).scalar_one_or_none()
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="layout not found")
    return layout


def _anchors_json(anchors) -> dict:
    return {k: a.model_dump() for k, a in anchors.items()}


@router.get("/statement-layouts", response_model=list[LayoutRead])
async def list_layouts(ctx: RequestContext = Depends(require_permission("transaction.create"))) -> list[LayoutRead]:
    return [read(ctx, l) for l in await usable(ctx)]


@router.post("/statement-layouts", response_model=LayoutRead, status_code=status.HTTP_201_CREATED)
async def create_layout(payload: LayoutIn, ctx: RequestContext = Depends(require_permission(MANAGE))) -> LayoutRead:
    layout = StatementLayout(
        id=uuid.uuid4(), household_id=ctx.household_id, name=payload.name.strip(), bank=payload.bank.strip(),
        anchors=_anchors_json(payload.anchors), status="private", created_by=ctx.user.id,
    )
    ctx.db.add(layout)
    await ctx.db.flush()
    return read(ctx, layout)


@router.patch("/statement-layouts/{layout_id}", response_model=LayoutRead)
async def edit_layout(
    layout_id: uuid.UUID, payload: LayoutPatch, ctx: RequestContext = Depends(require_permission(MANAGE))
) -> LayoutRead:
    layout = await _own(ctx, layout_id)
    if layout.status == "offered":  # the admin must not share something other than what was offered
        layout.status, layout.offered_at = "private", None
    if payload.name is not None:
        layout.name = payload.name.strip()
    if payload.bank is not None:
        layout.bank = payload.bank.strip()
    if payload.anchors is not None:
        layout.anchors = _anchors_json(payload.anchors)
    await ctx.db.flush()
    return read(ctx, layout)


@router.delete("/statement-layouts/{layout_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_layout(layout_id: uuid.UUID, ctx: RequestContext = Depends(require_permission(MANAGE))) -> Response:
    await ctx.db.delete(await _own(ctx, layout_id))
    await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/statement-layouts/{layout_id}/offer", response_model=LayoutRead)
async def offer_layout(layout_id: uuid.UUID, ctx: RequestContext = Depends(require_permission(MANAGE))) -> LayoutRead:
    layout = await _own(ctx, layout_id)
    if layout.status not in ("private", "declined"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this layout is already offered")
    layout.status, layout.offered_at, layout.admin_note = "offered", datetime.now(UTC), None
    await ctx.db.flush()
    return read(ctx, layout)


@router.post("/statement-layouts/{layout_id}/withdraw-offer", response_model=LayoutRead)
async def withdraw_offer(layout_id: uuid.UUID, ctx: RequestContext = Depends(require_permission(MANAGE))) -> LayoutRead:
    layout = await _own(ctx, layout_id)
    if layout.status != "offered":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="this layout is not offered")
    layout.status, layout.offered_at = "private", None
    await ctx.db.flush()
    return read(ctx, layout)


def other_line(line: PrintedLine) -> OtherLine:
    """A statement line as the preview sends it (positions to a tenth of a point)."""
    return OtherLine(
        text=line.text,
        pieces=[PieceOut(x0=round(p.x0, 1), x1=round(p.x1, 1), text=p.text) for p in line.pieces],
        above=other_line(line.above) if line.above else None,
    )


def _printed(line: LineIn, above: bool = True) -> PrintedLine:
    return PrintedLine(
        text=line.text, pieces=tuple(Piece(p.x0, p.x1, p.text) for p in line.pieces),
        above=_printed(line.above, above=False) if above and line.above else None,
    )


def _totals(layout: StatementLayout, other: list[PrintedLine], amounts: list[Decimal]) -> Totals:
    figures = layouts.find_figures(other, anchors_of(layout))
    checks = [CheckOut(**c.__dict__) for c in layouts.checks(amounts, figures)]
    return Totals(layout_id=layout.id, layout_name=layout.name, figures=figures, checks=checks)


@router.post("/statement-layouts/{layout_id}/check", response_model=Totals)
async def check_layout(
    layout_id: uuid.UUID, payload: CheckIn, ctx: RequestContext = Depends(require_permission("transaction.create"))
) -> Totals:
    """A statement's totals checked with a layout, from the lines its preview already read (no second upload)."""
    layout = await find_usable(ctx, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="layout not found")
    return _totals(layout, [_printed(line) for line in payload.other_lines], payload.amounts)


async def preview_totals(
    ctx: RequestContext, chosen: uuid.UUID | None, from_card: bool, other: list[PrintedLine], amounts: list[Decimal]
) -> tuple[Totals | None, list[SuggestedLayout]]:
    """The statement's totals checked with the chosen layout, or layouts that fit when none is chosen."""
    if chosen is None:
        options = await usable(ctx)
        ids = layouts.suggest([(l.id, l.household_id == ctx.household_id, anchors_of(l)) for l in options], other)
        by_id = {l.id: l for l in options}
        return None, [SuggestedLayout(id=i, name=by_id[i].name, bank=by_id[i].bank) for i in ids]
    layout = await find_usable(ctx, chosen)
    if layout is None:
        if not from_card:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="layout not found")
        return Totals(layout_id=chosen, layout_name=None, withdrawn=True), []
    return _totals(layout, other, amounts), []
