"""Background runner: makes due recurring entries without anyone having the app open.

Each pass finds households with a due schedule (on the system connection, which sees every
household), then works one household at a time on an ordinary RLS-scoped session acting as the
schedule's creator (or the household owner when the creator is gone). A failure in one household
is logged and never stops the others or the loop.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime

from sqlalchemy import select

from app.api.deps import RequestContext, attach_line_key
from app.core import db as core_db
from app.core.config import settings
from app.models.holding import DepositEvent, Holding
from app.models.household import Household
from app.models.loan import Loan, LoanInstallment
from app.models.recurring_entry import RecurringEntry
from app.models.user import AppUser
from app.services.deposit_posting import post_due_instalments
from app.services.loans import post_due as post_due_installments
from app.services.recurring import generate_due

log = logging.getLogger(__name__)


async def run_once(today: date | None = None) -> int:
    """One pass over every household; returns how many entries were made."""
    today = today or date.today()
    async with core_db.system_session() as system:
        rows = (
            await system.execute(
                select(RecurringEntry.household_id, RecurringEntry.created_by, Household.owner_user_id)
                .join(Household, Household.id == RecurringEntry.household_id)
                .where(
                    RecurringEntry.active.is_(True),
                    RecurringEntry.next_due.is_not(None),
                    RecurringEntry.next_due <= today,
                    Household.is_active.is_(True),
                )
            )
        ).all()
        households: dict[uuid.UUID, uuid.UUID] = {}
        for household_id, created_by, owner in rows:
            households.setdefault(household_id, created_by or owner)
        loan_rows = (
            await system.execute(
                select(Loan.household_id, Loan.created_by, Household.owner_user_id)
                .join(Household, Household.id == Loan.household_id)
                .join(LoanInstallment, LoanInstallment.loan_id == Loan.id)
                .where(
                    Loan.active.is_(True), LoanInstallment.status == "scheduled",
                    LoanInstallment.due_date <= today, Household.is_active.is_(True),
                )
            )
        ).all()
        for household_id, created_by, owner in loan_rows:
            households.setdefault(household_id, created_by or owner)
        deposit_rows = (
            await system.execute(
                select(Holding.household_id, Holding.created_by, Household.owner_user_id)
                .join(Household, Household.id == Holding.household_id)
                .join(DepositEvent, DepositEvent.holding_id == Holding.id)
                .where(
                    Holding.closed_on.is_(None), DepositEvent.kind == "instalment", DepositEvent.status == "waiting",
                    DepositEvent.due_date <= today, Household.is_active.is_(True),
                )
            )
        ).all()
        for household_id, created_by, owner in deposit_rows:
            households.setdefault(household_id, created_by or owner)
        users = {
            u.id: u
            for u in (
                await system.execute(select(AppUser).where(AppUser.id.in_(set(households.values()))))
            ).scalars()
        }
    made = 0
    for household_id, user_id in households.items():
        user = users.get(user_id)
        if user is None:
            continue
        try:
            async with core_db.SessionFactory() as session:
                async with session.begin():
                    await core_db.set_rls_context(
                        session, household_id=str(household_id), user_id=str(user_id)
                    )
                    await attach_line_key(session, household_id)  # entries it posts may be split
                    ctx = RequestContext(
                        db=session, user=user, member=None, household_id=household_id,
                        acting_as=True,
                    )
                    result = await generate_due(ctx, today)
                    made += result.created + result.drafted
                    made += await post_due_installments(ctx, today)
                    made += await post_due_instalments(ctx, today)
        except Exception:  # noqa: BLE001 - one household must not stop the rest
            log.exception("recurring entries failed for household %s", household_id)
    # each project's monthly plan is saved once its month starts (idempotent, so every pass is fine)
    from app.services.plan import save_current_months

    await save_current_months(today)
    return made


async def refresh_rates(today: date | None = None) -> int:
    """Fetch today's feed rates once a day (only when the feed is switched on)."""
    from app.services import rate_feed

    today = today or date.today()
    async with core_db.SessionFactory() as session:
        async with session.begin():
            await core_db.set_rls_context(session, household_id=None, user_id=None)
            if await rate_feed.already_have(session, today):
                return 0
            day, rates = await rate_feed.fetch()
            return await rate_feed.store(session, day, rates)


async def run_passes(now: datetime | None = None) -> None:
    """One round of every background pass. A failing pass is logged, emails the owner (once a day per
    pass, see ops_alert) and never stops the others."""
    from app.services import ops_alert

    async def failed(job: str, exc: Exception) -> None:
        await ops_alert.job_failed(job, exc, now)

    try:
        made = await run_once()
        if made:
            log.info("recurring entries made: %s", made)
        if settings.rate_feed_enabled:
            added = await refresh_rates()
            if added:
                log.info("exchange rates fetched: %s", added)
        if settings.price_feed_enabled:
            from app.services import price_feed

            priced = await price_feed.run_daily()
            if priced:
                log.info("holding prices fetched: %s", priced)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("recurring entries pass failed")
        await failed("recurring entries and prices", exc)
    try:
        from app.services.nominees import run_due

        changed = await run_due()
        if changed:
            log.info("nominee access updates: %s", changed)
        from app.services.reminders import run_reminders

        sent = await run_reminders()
        if sent:
            log.info("reminder emails sent: %s", sent)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("nominee pass failed")
        await failed("nominee access and reminder emails", exc)
    try:
        from app.services.notifications import run_notifications

        delivered = await run_notifications()
        if delivered:
            log.info("notifications sent: %s", delivered)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        log.exception("notifications pass failed")
        await failed("notifications", exc)


async def run_forever() -> None:
    while True:
        await run_passes()
        await asyncio.sleep(settings.recurring_interval_seconds)
