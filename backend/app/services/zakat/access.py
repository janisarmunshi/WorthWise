"""Who may open Zakat Manager.

Zakat records are one person's own. Everyone else gets 404, whatever their role: the organization's owner
and admins, an acting product admin (support) and a nominee (whose RLS user is the owner, so the app checks
here, not the database). The feature is off until the person switches it on in Profile.
"""

from __future__ import annotations

from fastapi import HTTPException, status

from app.api.deps import RequestContext


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "not found")


def require_person(ctx: RequestContext) -> None:
    """The signed-in person acting for themselves: not support acting as the organization, not a nominee."""
    if ctx.nominee or ctx.acting_as:
        raise _not_found()


def require_zakat(ctx: RequestContext) -> None:
    """``require_person`` and the person has switched Zakat Manager on."""
    require_person(ctx)
    if not ctx.user.zakat_enabled:
        raise _not_found()
