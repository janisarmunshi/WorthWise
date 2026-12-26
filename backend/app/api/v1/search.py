"""Global search: one box over entries, loans, money lent, recurring entries, deposits and more."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.services import rate_limit
from app.api.deps import RequestContext, require_household
from app.schemas.search import SearchResponse
from app.services.search import search_all
from app.services.search_query import MAX_QUERY, parse_query

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResponse)
async def search(
    q: str = Query(default="", max_length=MAX_QUERY),
    ctx: RequestContext = Depends(require_household),
) -> SearchResponse:
    rate_limit.hit("search", ctx.user.id)
    return await search_all(ctx, parse_query(q))
