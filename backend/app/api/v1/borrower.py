"""The borrower's public link: no sign-in, the HMAC token in the path is the only credential.

Every failure is the same 404, so a link that never existed, was tampered with or has been replaced
looks identical."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel

from app.core import db as core_db
from app.core.config import settings
from app.models.lending import Lending
from app.services import lending_reminders as lr
from app.services import rate_limit
from app.services import nominees as nominee_svc

router = APIRouter(tags=["borrower"])

GONE = "this link is not valid any more"


class BorrowerView(BaseModel):
    lender: str
    person: str
    currency: str
    owed: Decimal
    due_on: date | None
    reminders_on: bool
    stopped: bool
    whatsapp_available: bool
    whatsapp_agreed: bool


def _gone() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=GONE)


async def _found(token: str) -> Lending:
    ln = await lr.find_by_token(token)
    if ln is None:
        raise _gone()
    return ln


async def _view(ln: Lending) -> BorrowerView:
    """The loan as the borrower may see it, read fresh (so a write just made is included)."""
    async with core_db.system_session() as s:
        fresh = await s.get(Lending, ln.id)
        if fresh is None:
            raise _gone()
        lender = await lr.lender_for(s, fresh)
        owed = max((await lr.owed_for(s, [fresh.id]))[fresh.id], Decimal(0))  # never a negative amount
        stopped = lr.is_stopped(fresh)
        return BorrowerView(
            lender=lender.name, person=fresh.person, currency=fresh.currency, owed=owed.quantize(Decimal("0.01")),
            due_on=fresh.due_on, reminders_on=fresh.reminder_mode == "auto" and not stopped, stopped=stopped,
            whatsapp_available=bool(settings.whatsapp_enabled and fresh.contact_phone is not None),
            whatsapp_agreed=fresh.whatsapp_consent_at is not None,
        )


async def _write(ln: Lending, change) -> None:
    """Apply `change(row)` to the loan under the organization's row-level security."""
    async with core_db.system_session() as s:
        lender = await lr.lender_for(s, ln)
    user_id = lender.user_id or ln.created_by or uuid.uuid4()
    session = await nominee_svc.scoped_session(ln.household_id, user_id)
    try:
        row = await session.get(Lending, ln.id)
        if row is None:
            raise _gone()
        change(row)
        await session.commit()
    finally:
        await session.close()


@router.get("/borrower/{token}", response_model=BorrowerView)
async def borrower_view(token: str, request: Request) -> BorrowerView:
    rate_limit.hit("borrower", rate_limit.client_address(request))
    return await _view(await _found(token))


@router.post("/borrower/{token}/stop", response_model=BorrowerView)
async def borrower_stop(token: str, request: Request) -> BorrowerView:
    rate_limit.hit("borrower", rate_limit.client_address(request))
    ln = await _found(token)

    def stop(row: Lending) -> None:
        lr.record_stop(row, datetime.now(UTC))

    await _write(ln, stop)
    return await _view(ln)


@router.post("/borrower/{token}/whatsapp", response_model=BorrowerView)
async def borrower_whatsapp(token: str, request: Request) -> BorrowerView:
    rate_limit.hit("borrower", rate_limit.client_address(request))
    ln = await _found(token)
    if not settings.whatsapp_enabled or ln.contact_phone is None:
        raise _gone()

    def agree(row: Lending) -> None:
        if row.whatsapp_consent_at is None:
            row.whatsapp_consent_at = datetime.now(UTC)

    await _write(ln, agree)
    return await _view(ln)
