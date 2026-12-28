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
from app.models.account import Account
from app.models.debtor import Debtor
from app.services import debt_accounts
from app.services import lending_reminders as lr
from app.services import rate_limit
from app.services import nominees as nominee_svc

router = APIRouter(tags=["borrower"])

GONE = "this link is not valid any more"


class BorrowerView(BaseModel):
    lender: str
    person: str
    # None for an account whose entries are in more than one currency: nothing is converted, and
    # no amount is better than 0.00, which would read as paid
    currency: str | None
    owed: Decimal | None
    due_on: date | None
    reminders_on: bool
    stopped: bool
    whatsapp_available: bool
    whatsapp_agreed: bool


def _gone() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=GONE)


async def _found(token: str) -> Debtor:
    d = await lr.find_by_token(token)
    if d is None:
        raise _gone()
    return d


async def _view(d: Debtor) -> BorrowerView:
    """What the person may see, read fresh (so a write just made is included): their own name, the
    sender's, what is owed and when it was due; never the account's name or the entries."""
    async with core_db.system_session() as s:
        fresh = await s.get(Debtor, d.id)
        if fresh is None:
            raise _gone()
        loan = await debt_accounts.loan_for(s, fresh.account_id)
        sender = await lr.sender_for(s, fresh, loan)
        if loan is not None:
            person, currency, due_on = loan.person, loan.currency, loan.due_on
            owed = (await lr.owed_for(s, [loan.id]))[loan.id]
        else:
            account = await s.get(Account, fresh.account_id)
            if account is None:
                raise _gone()
            debt = await debt_accounts.account_debt(
                s, fresh.household_id, account, fresh, date.today())
            person = fresh.name
            if debt is None:  # entries in more than one currency: nothing converted, nothing shown
                currency, owed, due_on = None, None, None
            else:
                currency, owed, due_on = debt.currency, debt.owed, debt.due_on
        if owed is not None:
            owed = max(owed, Decimal(0)).quantize(Decimal("0.01"))  # never a negative amount
        stopped = lr.is_stopped(fresh)
        return BorrowerView(
            lender=sender.name, person=person, currency=currency, owed=owed,
            due_on=due_on, reminders_on=fresh.enabled and not stopped, stopped=stopped,
            whatsapp_available=bool(settings.whatsapp_enabled and fresh.phone is not None),
            whatsapp_agreed=fresh.whatsapp_consent_at is not None,
        )


async def _write(d: Debtor, change) -> None:
    """Apply `change(row)` to the setup under the organization's row-level security."""
    async with core_db.system_session() as s:
        loan = await debt_accounts.loan_for(s, d.account_id)
        sender = await lr.sender_for(s, d, loan)
        fallback = loan.created_by if loan is not None else d.set_up_by
    user_id = sender.user_id or fallback or uuid.uuid4()
    session = await nominee_svc.scoped_session(d.household_id, user_id)
    try:
        row = await session.get(Debtor, d.id)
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
    d = await _found(token)

    def stop(row: Debtor) -> None:
        lr.record_stop(row, datetime.now(UTC))

    await _write(d, stop)
    return await _view(d)


@router.post("/borrower/{token}/whatsapp", response_model=BorrowerView)
async def borrower_whatsapp(token: str, request: Request) -> BorrowerView:
    rate_limit.hit("borrower", rate_limit.client_address(request))
    d = await _found(token)
    if not settings.whatsapp_enabled or d.phone is None:
        raise _gone()

    def agree(row: Debtor) -> None:
        if row.whatsapp_consent_at is None:
            row.whatsapp_consent_at = datetime.now(UTC)

    await _write(d, agree)
    return await _view(d)
