"""The person's own Zakat history: one append-only row per change, in the request session."""

from __future__ import annotations

import uuid

from app.api.deps import RequestContext
from app.models.zakat import ZakatAudit


async def record(
    ctx: RequestContext,
    entity: str,
    entity_id: uuid.UUID | None,
    action: str,
    before: dict | None,
    after: dict | None,
) -> None:
    ctx.db.add(ZakatAudit(
        household_id=ctx.household_id, user_id=ctx.user.id,
        entity=entity, entity_id=entity_id, action=action, before=before, after=after,
    ))
    await ctx.db.flush()
