"""Current user + preferences."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import (
    RequestContext,
    get_bearer,
    get_context,
    require_fresh_sign_in,
    require_household,
)
from app.schemas.user import (
    NotificationSettings,
    NotificationSettingsIn,
    OptionalFeatures,
    PreferencesUpdate,
    UserRead,
)
from app.services.authyantra_client import (
    AuthYantraClient,
    AuthYantraError,
    AuthYantraRefused,
    AuthYantraUnavailable,
    HandOverFirst,
    get_authyantra_client,
    request_account_deletion,
)
from app.services.currencies import assert_known_currency

router = APIRouter(tags=["me"])


@router.get("/me", response_model=UserRead)
async def read_me(ctx: RequestContext = Depends(get_context)) -> UserRead:
    return UserRead.model_validate(ctx.user)


@router.patch("/me/preferences", response_model=UserRead)
async def update_preferences(
    payload: PreferencesUpdate,
    ctx: RequestContext = Depends(get_context),
) -> UserRead:
    data = payload.model_dump(exclude_unset=True)
    if "default_currency" in data and data["default_currency"]:
        data["default_currency"] = data["default_currency"].upper()
    for field, value in data.items():
        setattr(ctx.user, field, value)
    await ctx.db.flush()
    return UserRead.model_validate(ctx.user)


class ReportCurrencyBody(BaseModel):
    currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.put("/me/report-currency")
async def set_report_currency(
    body: ReportCurrencyBody, ctx: RequestContext = Depends(require_household)
) -> dict[str, str | None]:
    """The currency this member reads reports in; ``null`` follows the organisation's."""
    if ctx.member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="acting-as has no member preferences",
        )
    code = await assert_known_currency(ctx.db, body.currency) if body.currency else None
    ctx.member.report_currency = code
    await ctx.db.flush()
    return {"currency": code}


class SignupSource(BaseModel):
    source: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")


@router.post("/me/signup-source", status_code=status.HTTP_204_NO_CONTENT)
async def record_signup_source(
    body: SignupSource, ctx: RequestContext = Depends(get_context)
) -> None:
    """Remember the link a new person signed up from. First touch wins; only in their first day."""
    from datetime import UTC, datetime, timedelta

    user = ctx.user
    if user.signup_source is None and user.created_at >= datetime.now(UTC) - timedelta(days=1):
        user.signup_source = body.source.lower()
        await ctx.db.flush()


class ReferralInfo(BaseModel):
    code: str
    link: str
    joined: int


class ReferredBy(BaseModel):
    code: str = Field(min_length=1, max_length=16, pattern=r"^[A-Za-z0-9]+$")


@router.get("/me/referral", response_model=ReferralInfo)
async def my_referral(ctx: RequestContext = Depends(get_context)) -> ReferralInfo:
    """Your personal invite link, and how many people joined through it."""
    import secrets

    from sqlalchemy import func, select

    from app.core.config import settings
    from app.models.user import AppUser

    user = ctx.user
    if not user.referral_code:
        alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alike characters
        user.referral_code = "".join(secrets.choice(alphabet) for _ in range(8))
        await ctx.db.flush()
    # who joined is read across organisations, on the read-only system connection
    from app.core.db import system_session

    async with system_session() as s:
        joined = (
            await s.execute(select(func.count()).select_from(AppUser).where(AppUser.referred_by_id == user.id))
        ).scalar_one()
    return ReferralInfo(
        code=user.referral_code,
        link=f"{settings.frontend_base_url}/?ref={user.referral_code}",
        joined=joined,
    )


@router.post("/me/referred-by", status_code=status.HTTP_204_NO_CONTENT)
async def record_referred_by(body: ReferredBy, ctx: RequestContext = Depends(get_context)) -> None:
    """Remember who sent a new person (first touch, first day only, never yourself)."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.core.db import system_session
    from app.models.user import AppUser

    user = ctx.user
    if user.referred_by_id is not None or user.created_at < datetime.now(UTC) - timedelta(days=1):
        return
    async with system_session() as s:
        referrer = (
            await s.execute(select(AppUser.id).where(AppUser.referral_code == body.code.lower()))
        ).scalar_one_or_none()
    if referrer is None or referrer == user.id:
        return
    user.referred_by_id = referrer
    if user.signup_source is None:
        user.signup_source = "referral"
    await ctx.db.flush()


class AccountDeletion(BaseModel):
    erase_on: str
    grace_days: int


@router.post("/me/delete-account", response_model=AccountDeletion)
async def delete_my_account(
    ctx: RequestContext = Depends(get_context),
    bearer: str = Depends(get_bearer),
    ay: AuthYantraClient = Depends(get_authyantra_client),
) -> AccountDeletion:
    """Close your account now; it is erased after the grace period unless you keep it from the email.

    Needs a password confirmed in the last few minutes. Refused while you own organizations other
    people use (409 with their names): hand them over first.
    """
    if ctx.nominee or ctx.acting_as:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only you can delete your account")
    require_fresh_sign_in(ctx)
    try:
        data = await request_account_deletion(ay, bearer)
    except HandOverFirst as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "hand_over_first", "organizations": exc.organizations},
        ) from exc
    except (AuthYantraError, AuthYantraRefused, AuthYantraUnavailable) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="could not reach the sign-in service; try again"
        ) from exc
    return AccountDeletion(erase_on=str(data["erase_on"]), grace_days=int(data.get("grace_days", 7)))


class ReminderSetting(BaseModel):
    days_before: int
    default: bool = False


@router.get("/me/reminders", response_model=ReminderSetting)
async def my_reminders(ctx: RequestContext = Depends(get_context)) -> ReminderSetting:
    """How many days ahead you get email reminders in this organization (0 = off)."""
    from sqlalchemy import select

    from app.models.reminder import ReminderPref
    from app.services.reminders import days_for

    pref = (
        await ctx.db.execute(
            select(ReminderPref).where(ReminderPref.household_id == ctx.household_id, ReminderPref.user_id == ctx.user.id)
        )
    ).scalar_one_or_none()
    role = ctx.member.org_role if ctx.member else ""
    return ReminderSetting(days_before=days_for(pref, role), default=pref is None or pref.days_before is None)


class ReminderUpdate(BaseModel):
    days_before: int


@router.put("/me/reminders", response_model=ReminderSetting)
async def set_my_reminders(body: ReminderUpdate, ctx: RequestContext = Depends(get_context)) -> ReminderSetting:
    from sqlalchemy import select

    from app.models.reminder import REMINDER_CHOICES, ReminderPref

    if ctx.nominee or ctx.member is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only members have reminders here")
    if body.days_before not in REMINDER_CHOICES:
        raise HTTPException(status_code=422, detail=f"choose one of {REMINDER_CHOICES} days (0 = off)")
    pref = (
        await ctx.db.execute(
            select(ReminderPref).where(ReminderPref.household_id == ctx.household_id, ReminderPref.user_id == ctx.user.id)
        )
    ).scalar_one_or_none()
    if pref is None:
        pref = ReminderPref(household_id=ctx.household_id, user_id=ctx.user.id)
        ctx.db.add(pref)
    pref.days_before = body.days_before
    await ctx.db.flush()
    return ReminderSetting(days_before=body.days_before, default=False)


def _notification_settings(user) -> NotificationSettings:
    from app.services import todo_alerts
    from app.services.notifications import whatsapp_ready

    return NotificationSettings(
        whatsapp_number=user.whatsapp_number, whatsapp_opt_in=user.whatsapp_opt_in_at is not None,
        todo_alert_email=user.todo_alert_email, todo_alert_whatsapp=user.todo_alert_whatsapp,
        subscription_alert_email=user.subscription_alert_email, subscription_alert_whatsapp=user.subscription_alert_whatsapp,
        whatsapp_available=whatsapp_ready(todo_alerts.KIND),
        todo_alert_inapp=user.todo_alert_inapp, subscription_alert_inapp=user.subscription_alert_inapp,
        promo_messages=user.promo_off_at is None,
    )


@router.get("/me/notifications", response_model=NotificationSettings)
async def my_notifications(ctx: RequestContext = Depends(get_context)) -> NotificationSettings:
    """Your WhatsApp number, whether you agreed to WhatsApp notifications, and your to-do alert switches."""
    return _notification_settings(ctx.user)


@router.put("/me/notifications", response_model=NotificationSettings)
async def set_my_notifications(body: NotificationSettingsIn, ctx: RequestContext = Depends(get_context)) -> NotificationSettings:
    """A new or removed number needs the agreement again; agreeing needs a number."""
    from datetime import UTC, datetime

    user = ctx.user
    sent = body.model_fields_set
    if "whatsapp_number" in sent and body.whatsapp_number != user.whatsapp_number:
        user.whatsapp_number = body.whatsapp_number
        user.whatsapp_opt_in_at = None
    if body.whatsapp_opt_in is True:
        if not user.whatsapp_number:
            raise HTTPException(status_code=422, detail="add a WhatsApp number first")
        if user.whatsapp_opt_in_at is None:
            user.whatsapp_opt_in_at = datetime.now(UTC)
    elif body.whatsapp_opt_in is False:
        user.whatsapp_opt_in_at = None
    if body.todo_alert_email is not None:
        user.todo_alert_email = body.todo_alert_email
    if body.todo_alert_whatsapp is not None:
        user.todo_alert_whatsapp = body.todo_alert_whatsapp
    if body.subscription_alert_email is not None:
        user.subscription_alert_email = body.subscription_alert_email
    if body.subscription_alert_whatsapp is not None:
        user.subscription_alert_whatsapp = body.subscription_alert_whatsapp
    if body.todo_alert_inapp is not None:
        user.todo_alert_inapp = body.todo_alert_inapp
    if body.subscription_alert_inapp is not None:
        user.subscription_alert_inapp = body.subscription_alert_inapp
    if body.promo_messages is True:
        user.promo_off_at = None
    elif body.promo_messages is False and user.promo_off_at is None:
        user.promo_off_at = datetime.now(UTC)
    await ctx.db.flush()
    return _notification_settings(user)


@router.get("/me/optional-features", response_model=OptionalFeatures)
async def my_optional_features(ctx: RequestContext = Depends(get_context)) -> OptionalFeatures:
    """The features you have switched on for yourself (each is off until you do)."""
    return OptionalFeatures(zakat_manager=ctx.user.zakat_enabled)


@router.put("/me/optional-features", response_model=OptionalFeatures)
async def set_my_optional_features(body: OptionalFeatures, ctx: RequestContext = Depends(get_context)) -> OptionalFeatures:
    """Switching Zakat Manager off hides it and keeps your records; switching it on again shows them as they were."""
    from datetime import UTC, datetime

    if ctx.acting_as or ctx.nominee:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="only you can change your optional features")
    user = ctx.user
    user.zakat_enabled = body.zakat_manager
    if body.zakat_manager and user.zakat_enabled_at is None:
        user.zakat_enabled_at = datetime.now(UTC)
    await ctx.db.flush()
    return OptionalFeatures(zakat_manager=user.zakat_enabled)
