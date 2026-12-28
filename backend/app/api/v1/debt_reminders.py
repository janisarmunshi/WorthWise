"""Reminder levels and the owner's own wording for money owed to the account holder."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.api.deps import RequestContext, require_any_permission, require_permission
from app.models.debtor import DebtReminderSettings
from app.schemas.debt_reminders import PreviewIn, PreviewOut, SettingsIn, SettingsOut
from app.services import debt_wording as wording
from app.services.lending_reminders import clean_name

router = APIRouter(prefix="/debt-reminders", tags=["debt-reminders"])

MANAGE = "account.manage"
PEOPLE = require_any_permission(MANAGE, "transaction.create")


@router.get("/settings", response_model=SettingsOut)
async def get_settings(ctx: RequestContext = Depends(PEOPLE)) -> SettingsOut:
    row = (
        await ctx.db.execute(
            select(DebtReminderSettings).where(DebtReminderSettings.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    return SettingsOut(
        heads_up=row.heads_up if row else True,
        saved=row is not None,
        levels=wording.effective_levels(row.levels if row else None),
    )


@router.put("/settings", response_model=SettingsOut)
async def put_settings(body: SettingsIn, ctx: RequestContext = Depends(require_permission(MANAGE))) -> SettingsOut:
    levels = []
    for i, lv in enumerate(body.levels):
        levels.append({
            "start_days": lv.start_days,
            "every_days": None if i == 0 else lv.every_days,
            "max_count": lv.max_count,
            "subject": (lv.subject or "").strip() or None,
            "body": (lv.body or "").strip() or None,
        })
    row = (
        await ctx.db.execute(
            select(DebtReminderSettings).where(DebtReminderSettings.household_id == ctx.household_id)
        )
    ).scalar_one_or_none()
    if row is None:
        row = DebtReminderSettings(household_id=ctx.household_id, levels=levels, heads_up=body.heads_up)
        ctx.db.add(row)
    else:
        row.levels = levels
        row.heads_up = body.heads_up
    await ctx.db.flush()
    return SettingsOut(heads_up=row.heads_up, saved=True, levels=wording.effective_levels(row.levels))


@router.post("/preview", response_model=PreviewOut)
async def preview(body: PreviewIn, ctx: RequestContext = Depends(PEOPLE)) -> PreviewOut:
    your_name = clean_name(ctx.user.display_name, "You")
    d_subject, d_body = wording.DEFAULT_WORDING[body.level]
    values = wording.Values(
        name="Kofi", amount_owed="GHS 1,200.00", oldest_date="1 Nov 2026", days_late="27",
        due_date="6 Nov 2026", interest_rate="", your_name=your_name,
    )
    subject, text = wording.render(
        (body.subject or "").strip() or d_subject, (body.body or "").strip() or d_body, values
    )
    subject, text = wording.email_text(
        subject, text, f"Automated message from countpanda.com, sent for {your_name}",
        "https://countpanda.com/borrower/…",
    )
    return PreviewOut(subject=subject, body=text, your_name=your_name)
