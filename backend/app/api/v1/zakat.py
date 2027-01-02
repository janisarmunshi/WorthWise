"""Zakat Manager: each person's own, private Zakat records (off until they switch it on)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.api.deps import RequestContext, get_context
from app.models.household import Household
from app.models.zakat import ZakatSettings
from app.schemas.zakat import (
    Anniversary,
    CalendarName,
    HijriYear,
    ZakatSettingsIn,
    ZakatSettingsRead,
    ZakatStatus,
)
from app.services.currencies import assert_known_currency
from app.services.zakat import hijri
from app.services.zakat.access import require_zakat
from app.services.zakat.audit import record

router = APIRouter(prefix="/zakat", tags=["zakat"])

SETTINGS_FIELDS = ("rule_set", "calendar", "day_offset", "anniversary_month", "anniversary_day", "currency")


@router.get("/status", response_model=ZakatStatus)
async def zakat_status(ctx: RequestContext = Depends(get_context)) -> ZakatStatus:
    require_zakat(ctx)
    return ZakatStatus(enabled=True)


# ---- settings ------------------------------------------------------------------------------------------

def _today(ctx: RequestContext) -> date:
    tz = ctx.user.time_zone
    try:
        return datetime.now(ZoneInfo(tz) if tz else UTC).date()
    except (KeyError, ValueError):  # a zone name the server does not know
        return datetime.now(UTC).date()


async def _own_settings(ctx: RequestContext) -> ZakatSettings | None:
    return (await ctx.db.execute(select(ZakatSettings).where(
        ZakatSettings.household_id == ctx.household_id, ZakatSettings.user_id == ctx.user.id,
    ))).scalar_one_or_none()


async def _default_currency(ctx: RequestContext) -> str | None:
    if ctx.user.default_currency:
        return ctx.user.default_currency
    hh = await ctx.db.get(Household, ctx.household_id)
    return hh.base_currency if hh else None


def _snapshot(row: ZakatSettings) -> dict:
    return {f: getattr(row, f) for f in SETTINGS_FIELDS}


async def _read(ctx: RequestContext, row: ZakatSettings | None) -> ZakatSettingsRead:
    today = _today(ctx)
    calendar = row.calendar if row else "umm_al_qura"
    offset = row.day_offset if row else 0
    anniversary = None
    if row and row.anniversary_month and row.anniversary_day:
        occ = hijri.next_occurrence(row.anniversary_month, row.anniversary_day, today, calendar, offset)
        anniversary = Anniversary(
            hijri=hijri.format_hijri(occ.hijri), gregorian=occ.gregorian,
            shortened=occ.shortened, approximate=occ.hijri.approximate,
        )
    return ZakatSettingsRead(
        rule_set=row.rule_set if row else None,
        calendar=calendar,
        day_offset=offset,
        anniversary_month=row.anniversary_month if row else None,
        anniversary_day=row.anniversary_day if row else None,
        currency=(row.currency if row and row.currency else await _default_currency(ctx)),
        anniversary=anniversary,
        today_hijri=hijri.format_hijri(hijri.to_hijri(today, calendar, offset)),
    )


@router.get("/settings", response_model=ZakatSettingsRead)
async def get_settings(ctx: RequestContext = Depends(get_context)) -> ZakatSettingsRead:
    require_zakat(ctx)
    return await _read(ctx, await _own_settings(ctx))


@router.put("/settings", response_model=ZakatSettingsRead)
async def put_settings(body: ZakatSettingsIn, ctx: RequestContext = Depends(get_context)) -> ZakatSettingsRead:
    require_zakat(ctx)
    changes = body.model_dump(include=body.model_fields_set & set(SETTINGS_FIELDS))
    if changes.get("currency"):
        changes["currency"] = await assert_known_currency(ctx.db, changes["currency"])
    row = await _own_settings(ctx)
    before = _snapshot(row) if row else None
    if row is None:
        row = ZakatSettings(household_id=ctx.household_id, user_id=ctx.user.id, calendar="umm_al_qura", day_offset=0)
        ctx.db.add(row)
    for field, value in changes.items():
        setattr(row, field, value)
    await ctx.db.flush()
    await record(ctx, "settings", row.id, "create" if before is None else "update", before, _snapshot(row))
    return await _read(ctx, row)


@router.get("/calendar", response_model=HijriYear)
async def get_calendar(
    year: int = Query(ge=1300, le=1600),
    calendar: CalendarName = "umm_al_qura",
    offset: int = Query(default=0, ge=-2, le=2),
    ctx: RequestContext = Depends(get_context),
) -> HijriYear:
    """Month lengths for the Hijri date picker (the local offset shifts dates, not lengths)."""
    require_zakat(ctx)
    return HijriYear(
        year=year,
        month_lengths=[hijri.month_length(year, m, calendar) for m in range(1, 13)],
        month_names=list(hijri.MONTH_NAMES),
    )
