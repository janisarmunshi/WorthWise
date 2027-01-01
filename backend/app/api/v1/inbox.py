"""The bell: ``/me/inbox`` (the list), ``/me/inbox/count`` (the badge), ``/me/inbox/read`` and
``/me/inbox/promo-off``.

For the signed-in person only, in the organisation their token is for. A nominee reading someone's books
and support acting as an organisation get 403: the bell belongs to the person, never to a view of
someone else's organisation."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.deps import RequestContext, get_context
from app.schemas.inbox import InboxCount, InboxItem, InboxPage, InboxRead
from app.services import inbox

router = APIRouter(tags=["inbox"])

NOT_YOURS = "the bell belongs to the signed-in person"


def _now() -> datetime:
    return datetime.now(UTC)


def _mine(ctx: RequestContext):
    if ctx.nominee or ctx.acting_as or ctx.support or ctx.household_id is None or ctx.member is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOURS)
    return ctx.household_id


@router.get("/me/inbox", response_model=InboxPage)
async def my_inbox(
    before: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=30, ge=1, le=50),
    ctx: RequestContext = Depends(get_context),
) -> InboxPage:
    household_id = _mine(ctx)
    try:
        items, nxt = await inbox.page(ctx.db, ctx.user, household_id, _now(), before, limit)
    except inbox.BadCursor as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid cursor") from exc
    return InboxPage(items=[InboxItem(**vars(i)) for i in items], next=nxt)


@router.get("/me/inbox/count", response_model=InboxCount)
async def my_inbox_count(ctx: RequestContext = Depends(get_context)) -> InboxCount:
    household_id = _mine(ctx)
    return InboxCount(unread=await inbox.unread_count(ctx.db, ctx.user, household_id, _now()))


@router.post("/me/inbox/read", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def mark_inbox_read(body: InboxRead, ctx: RequestContext = Depends(get_context)) -> Response:
    household_id = _mine(ctx)
    wanted = None if body.all else {(r.source, r.id) for r in body.items}
    await inbox.mark_read(ctx.db, ctx.user, household_id, _now(), wanted)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/me/inbox/promo-off", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def promo_off(ctx: RequestContext = Depends(get_context)) -> Response:
    """The "Don't show offers" link on a promotional message."""
    _mine(ctx)
    if ctx.user.promo_off_at is None:
        ctx.user.promo_off_at = _now()
        await ctx.db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
