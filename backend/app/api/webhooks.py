"""authYantra lifecycle webhook receiver: ``POST /webhooks/authyantra``.

authYantra (``WebhookService._deliver_app``) POSTs a JSON body ``{"event", "timestamp", "data"}``
with these headers:

    X-AuthYantra-Event:         <event type>
    X-AuthYantra-Timestamp:     <unix seconds>
    X-AuthYantra-Signature-256: sha256=<hex HMAC-SHA256(secret, f"{ts}." + raw body)>

Verification order (nothing is parsed or written before the signature checks out):

1. no ``authyantra_webhook_secret`` configured -> 503 (receiver disabled);
2. missing / non-integer timestamp -> 401; more than 300 s from now -> 401 (replay guard);
3. missing ``sha256=`` prefix or a signature that fails ``hmac.compare_digest`` -> 401;
4. only then the JSON is parsed; malformed, or no ``event`` in the (signed) body -> 400; an
   ``X-AuthYantra-Event`` header that disagrees with the body -> 400.

Effects (all idempotent; delivery is at-least-once and ``user.*`` may arrive once per linked org):

* ``member.removed {org_id, user_id}``: delete the member row; revoke ``(user_id, org_id)``
  (even when CountPanda has never seen the user, so a token minted before removal is refused).
* ``member.role_changed {org_id, user_id, role}``: revoke ``(user_id, org_id)`` so the next request
  needs a fresh token carrying the new role; the membership stays.
* ``user.blocked`` / ``user.deleted {user_id}``: always revoke ``(user_id, USER_WIDE_ORG)``; for
  every household the user belongs to, also delete the member row and revoke
  ``(user_id, household.auth_org_id)``. ``user.deleted`` also clears the person's details on
  ``app_user`` (the row stays, so entries they made in shared books keep pointing somewhere).
* ``user.sessions_revoked {user_id}``: revoke ``(user_id, USER_WIDE_ORG)`` only; memberships stay
  (the person closed their account and may keep it within the grace period).
* ``org.deleted {org_id}``: always revoke ``(ORG_WIDE_SUB, org_id)``; if a household exists, mark
  it inactive and revoke every member's ``(sub, org_id)``. With ``"erase": true`` (its only member
  erased their account) the household and all its books are deleted instead.
* ``announcement.published {id, kind, title, body, link_url, link_label, show_from, show_until,
  published_at}``: checked again (kind, lengths, dates, link ``https://`` on exactly
  ``countpanda.com``) and stored by id; a repeat changes nothing and an earlier withdrawal sticks.
* ``announcement.withdrawn {id, withdrawn_at}``: marked withdrawn; an unknown id leaves a placeholder so
  a late publish cannot bring it back. Both answer 200 ``{"accepted": "<id>"}`` once stored (authYantra
  counts only that as delivered) and 400 when the payload is off, storing nothing.
* anything else: 204, no-op.

A revocation stores ``not_before = ceil(now)`` in whole seconds and only ever moves forward
(``GREATEST``). ``app.api.deps._check_revocation`` honours the wildcard markers.

Database access (ruling R24): lookups that must see across tenants go through the read-only
``system_session``; every write runs on the normal RLS (``ww_app``) session with the GUCs set for
the household being changed. ``token_revocation`` has no RLS.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import lookup_household
from app.core.config import settings
from app.core.db import SessionFactory, set_rls_context, system_session
from app.models.household import Household, HouseholdMember
from app.models.token_revocation import ORG_WIDE_SUB, USER_WIDE_ORG, TokenRevocation
from app.models.user import AppUser
from app.services import announcements, backup

logger = logging.getLogger(__name__)

router = APIRouter(tags=["webhooks"])

EVENT_HEADER = "X-AuthYantra-Event"
TIMESTAMP_HEADER = "X-AuthYantra-Timestamp"
SIGNATURE_HEADER = "X-AuthYantra-Signature-256"
SIGNATURE_PREFIX = "sha256="
MAX_SKEW_SECONDS = 300


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _verify(secret: str, request: Request, body: bytes) -> None:
    """Raise 401 unless the timestamp is fresh and the signature matches ``f"{ts}." + body``."""
    ts_raw = request.headers.get(TIMESTAMP_HEADER)
    if not ts_raw:
        raise _unauthorized("missing timestamp")
    try:
        ts = int(ts_raw)
    except ValueError as exc:
        raise _unauthorized("invalid timestamp") from exc
    if abs(int(time.time()) - ts) > MAX_SKEW_SECONDS:
        raise _unauthorized("stale timestamp")

    sig = request.headers.get(SIGNATURE_HEADER) or ""
    if not sig.startswith(SIGNATURE_PREFIX):
        raise _unauthorized("invalid signature")
    # Sign the header's exact bytes, so a re-formatted timestamp ("0123") cannot verify.
    expected = hmac.new(secret.encode(), ts_raw.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig[len(SIGNATURE_PREFIX) :].encode(), expected.encode()):
        raise _unauthorized("invalid signature")


def _parse(request: Request, body: bytes) -> tuple[str, dict[str, Any]]:
    """``(event, data)`` from a verified body; 400 when it is not the expected JSON shape."""
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError) as exc:
        raise _bad_request("malformed JSON") from exc
    if not isinstance(payload, dict):
        raise _bad_request("payload must be an object")
    # Only the body's event is signed; the header is not, so it is never trusted on its own and,
    # when sent, must agree with the body.
    event = payload.get("event")
    if not isinstance(event, str) or not event:
        raise _bad_request("missing event")
    header_event = request.headers.get(EVENT_HEADER)
    if header_event is not None and header_event != event:
        raise _bad_request("event mismatch")
    data = payload.get("data", {})
    if not isinstance(data, dict):
        raise _bad_request("data must be an object")
    return event, data


def _org_id(data: dict[str, Any]) -> uuid.UUID:
    try:
        return uuid.UUID(str(data["org_id"]))
    except (KeyError, ValueError) as exc:
        raise _bad_request("invalid org_id") from exc


def _sub(data: dict[str, Any]) -> str:
    sub = data.get("user_id")
    if not isinstance(sub, str) or not sub or len(sub) > 255:
        raise _bad_request("invalid user_id")
    return sub


# --- read-only lookups (system session, bypasses RLS) -------------------------------------------


@dataclass(frozen=True)
class _Membership:
    household_id: uuid.UUID
    org_id: uuid.UUID


async def _user_id(sub: str) -> uuid.UUID | None:
    async with system_session() as s:
        return (
            await s.execute(select(AppUser.id).where(AppUser.auth_subject == sub))
        ).scalar_one_or_none()


async def _memberships_of(user_id: uuid.UUID) -> list[_Membership]:
    async with system_session() as s:
        rows = (
            await s.execute(
                select(Household.id, Household.auth_org_id)
                .join(HouseholdMember, HouseholdMember.household_id == Household.id)
                .where(HouseholdMember.user_id == user_id)
            )
        ).all()
    return [_Membership(household_id=r[0], org_id=r[1]) for r in rows]


async def _member_subs(household_id: uuid.UUID) -> list[str]:
    async with system_session() as s:
        return list(
            (
                await s.execute(
                    select(AppUser.auth_subject)
                    .join(HouseholdMember, HouseholdMember.user_id == AppUser.id)
                    .where(HouseholdMember.household_id == household_id)
                )
            ).scalars()
        )


# --- writes (RLS session) -----------------------------------------------------------------------


async def _revoke(session: AsyncSession, sub: str, org_id: uuid.UUID, now: datetime) -> None:
    """Upsert the revocation marker; an existing ``not_before`` only ever moves forward.

    ``not_before`` is the CEILING of ``now`` in whole seconds (ruling R25). Token ``iat`` is whole
    seconds, so a token minted earlier in the same second as the event (``iat == floor(now)``) is
    refused by the strict ``iat < not_before`` check; a token minted from the next second passes.
    """
    not_before = datetime.fromtimestamp(math.ceil(now.timestamp()), UTC)
    stmt = pg_insert(TokenRevocation).values(sub=sub, org_id=org_id, not_before=not_before)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=[TokenRevocation.sub, TokenRevocation.org_id],
            set_={
                "not_before": func.greatest(TokenRevocation.not_before, stmt.excluded.not_before)
            },
        )
    )


async def _delete_member(
    session: AsyncSession, household_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    from app.services.zakat import forget as zakat_forget

    await set_rls_context(session, household_id=str(household_id), user_id=None)
    await session.execute(
        delete(HouseholdMember).where(
            HouseholdMember.household_id == household_id,
            HouseholdMember.user_id == user_id,
        )
    )
    # their private Zakat records there: they can no longer open it to delete them, and nobody else may see them
    await zakat_forget.delete_rows(session, household_id, user_id)


async def _deactivate_household(
    session: AsyncSession, household_id: uuid.UUID, owner_user_id: uuid.UUID
) -> None:
    # Household UPDATE is permitted to its owner under RLS.
    await set_rls_context(session, household_id=str(household_id), user_id=str(owner_user_id))
    result = await session.execute(
        update(Household).where(Household.id == household_id).values(is_active=False)
    )
    if result.rowcount != 1:  # would mean the RLS context is wrong; fail loudly so it is retried
        raise RuntimeError(f"could not deactivate household {household_id}")


# --- event handlers -----------------------------------------------------------------------------


async def _on_member_removed(data: dict[str, Any], now: datetime) -> None:
    org_id, sub = _org_id(data), _sub(data)
    household = await lookup_household(org_id)
    user_id = await _user_id(sub)
    async with SessionFactory() as session, session.begin():
        if household is not None and user_id is not None:
            await _delete_member(session, household.id, user_id)
        await _revoke(session, sub, org_id, now)


async def _on_member_role_changed(data: dict[str, Any], now: datetime) -> None:
    org_id, sub = _org_id(data), _sub(data)
    async with SessionFactory() as session, session.begin():
        await _revoke(session, sub, org_id, now)


async def _on_user_gone(data: dict[str, Any], now: datetime) -> None:
    sub = _sub(data)
    user_id = await _user_id(sub)
    memberships = await _memberships_of(user_id) if user_id is not None else []
    async with SessionFactory() as session, session.begin():
        # User-wide marker: the payload names no org, so this also covers orgs where CountPanda has
        # no member row (or no app_user) yet; a live token there must not JIT-create a membership.
        await _revoke(session, sub, USER_WIDE_ORG, now)
        for m in memberships:
            await _delete_member(session, m.household_id, user_id)
            await _revoke(session, sub, m.org_id, now)


async def _on_sessions_revoked(data: dict[str, Any], now: datetime) -> None:
    """The person closed their account: refuse every token they hold now. Memberships stay, so
    keeping the account (from the emailed link) brings everything back as it was."""
    sub = _sub(data)
    async with SessionFactory() as session, session.begin():
        await _revoke(session, sub, USER_WIDE_ORG, now)


async def _on_user_deleted(data: dict[str, Any], now: datetime) -> None:
    """Like a block, and the person's details are removed. Their entries in shared books stay; the
    row they point at no longer names anyone (shown as a deleted user)."""
    await _on_user_gone(data, now)
    user_id = await _user_id(_sub(data))
    if user_id is None:
        return
    async with SessionFactory() as session, session.begin():
        await session.execute(
            update(AppUser)
            .where(AppUser.id == user_id)
            .values(email=None, phone=None, display_name=None, avatar_url=None, email_verified=False,
                    whatsapp_number=None, whatsapp_opt_in_at=None)
        )
    from app.services.notifications import forget_person
    from app.services.zakat import forget as zakat_forget

    await forget_person(user_id)
    await zakat_forget.forget_person(user_id)


async def _on_org_deleted(data: dict[str, Any], now: datetime) -> None:
    org_id = _org_id(data)
    household = await lookup_household(org_id)
    subs = await _member_subs(household.id) if household is not None else []
    erase = data.get("erase") is True
    async with SessionFactory() as session, session.begin():
        # Org-wide marker: refuses every token for the org minted before now, even when no
        # household exists yet (so the owner's live token cannot create one).
        await _revoke(session, ORG_WIDE_SUB, org_id, now)
        if household is not None and erase:
            # its only member erased their account: the books go too
            await set_rls_context(
                session, household_id=str(household.id), user_id=str(household.owner_user_id)
            )
            await backup.erase(session, household.id)
        elif household is not None:
            await _deactivate_household(session, household.id, household.owner_user_id)
        for sub in subs:
            await _revoke(session, sub, org_id, now)
    if household is not None and erase:
        # receipts and documents, once the rows that named them are gone
        import shutil
        from pathlib import Path

        folder = (Path(settings.attachment_dir).resolve() / str(household.id)).resolve()
        if folder.parent == Path(settings.attachment_dir).resolve():
            shutil.rmtree(folder, ignore_errors=True)


async def _on_announcement_published(data: dict[str, Any], now: datetime) -> Response:
    try:
        values = announcements.validate_published(data)
    except ValueError as exc:
        raise _bad_request(str(exc)) from exc
    async with SessionFactory() as session, session.begin():
        await announcements.store_published(session, values)
    return JSONResponse({"accepted": str(values["id"])})


async def _on_announcement_withdrawn(data: dict[str, Any], now: datetime) -> Response:
    try:
        ident = announcements.parse_id(data.get("id"))
        raw = data.get("withdrawn_at")
        when = datetime.fromisoformat(str(raw)) if raw is not None else now
    except ValueError as exc:
        raise _bad_request(str(exc)) from exc
    if when.tzinfo is None:
        raise _bad_request("withdrawn_at needs a time zone")
    async with SessionFactory() as session, session.begin():
        await announcements.store_withdrawn(session, ident, when)
    return JSONResponse({"accepted": str(ident)})


HANDLERS = {
    "member.removed": _on_member_removed,
    "member.role_changed": _on_member_role_changed,
    "user.blocked": _on_user_gone,
    "user.deleted": _on_user_deleted,
    "user.sessions_revoked": _on_sessions_revoked,
    "org.deleted": _on_org_deleted,
    "announcement.published": _on_announcement_published,
    "announcement.withdrawn": _on_announcement_withdrawn,
}


@router.post("", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def receive_authyantra_webhook(request: Request) -> Response:
    secret = settings.authyantra_webhook_secret
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="webhook receiver not configured",
        )
    body = await request.body()  # raw bytes, before any parsing, so the HMAC input is exact
    _verify(secret, request, body)
    event, data = _parse(request, body)

    handler = HANDLERS.get(event)
    if handler is None:
        logger.info("ignoring authYantra webhook event %r", event)
    else:
        result = await handler(data, datetime.now(UTC))
        if isinstance(result, Response):
            return result
    return Response(status_code=status.HTTP_204_NO_CONTENT)
