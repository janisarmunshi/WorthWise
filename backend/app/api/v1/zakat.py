"""Zakat Manager: each person's own, private Zakat records (off until they switch it on)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import RequestContext, get_context
from app.schemas.zakat import ZakatStatus
from app.services.zakat.access import require_zakat

router = APIRouter(prefix="/zakat", tags=["zakat"])


@router.get("/status", response_model=ZakatStatus)
async def zakat_status(ctx: RequestContext = Depends(get_context)) -> ZakatStatus:
    require_zakat(ctx)
    return ZakatStatus(enabled=True)
