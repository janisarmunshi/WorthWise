"""Sign-up report for the product's own team (platform admins only): first-party numbers, nothing leaves.

Counts people who signed up, how many made a first entry, and how many share an organization with
someone, per day and per sign-up source. Reads across organizations on the read-only system role.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import text

from app.api import deps
from app.api.deps import _check_revocation, get_claims
from app.core.db import system_session
from app.core.security import TokenClaims
from app.models.token_revocation import USER_WIDE_ORG

router = APIRouter(tags=["admin"])


class SignupRow(BaseModel):
    key: str
    signups: int
    first_entry: int
    shared: int


class SignupReport(BaseModel):
    since: str
    totals: SignupRow
    by_day: list[SignupRow]
    by_source: list[SignupRow]


_SQL = """
WITH people AS (
    SELECT u.id, u.created_at, COALESCE(NULLIF(u.signup_source, ''), 'direct') AS source,
           EXISTS (SELECT 1 FROM "transaction" t WHERE t.entered_by = u.id) AS has_entry,
           EXISTS (
               SELECT 1 FROM household_member m
               WHERE m.user_id = u.id AND m.status = 'active'
                 AND (SELECT count(*) FROM household_member o
                      WHERE o.household_id = m.household_id AND o.status = 'active') > 1
           ) AS is_shared
    FROM app_user u
    WHERE u.created_at >= :since
)
SELECT {key} AS key, count(*) AS signups,
       count(*) FILTER (WHERE has_entry) AS first_entry,
       count(*) FILTER (WHERE is_shared) AS shared
FROM people GROUP BY 1 ORDER BY 1 {order}
"""


async def require_product_admin(claims: TokenClaims = Depends(get_claims)) -> TokenClaims:
    if not claims.product_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="platform admins only")
    # a signed-out or removed admin's token stops working here too, as everywhere else. Read on the
    # request (ww_app) connection, like get_context: the system role has no grant on this table.
    async with deps.SessionFactory() as session:
        await _check_revocation(session, claims, claims.org_id or USER_WIDE_ORG)
    return claims


async def _rows(key: str, order: str, since: datetime) -> list[SignupRow]:
    async with system_session() as session:
        result = await session.execute(text(_SQL.format(key=key, order=order)), {"since": since})
        return [
            SignupRow(key=str(r.key), signups=r.signups, first_entry=r.first_entry, shared=r.shared)
            for r in result
        ]


@router.get("/admin/signups", response_model=SignupReport)
async def signup_report(
    days: int = Query(30, ge=1, le=365),
    _claims: TokenClaims = Depends(require_product_admin),
) -> SignupReport:
    since = datetime.now(UTC) - timedelta(days=days)
    by_day = await _rows("to_char(created_at, 'YYYY-MM-DD')", "DESC", since)
    by_source = await _rows("source", "", since)
    total = SignupRow(
        key="total",
        signups=sum(r.signups for r in by_day),
        first_entry=sum(r.first_entry for r in by_day),
        shared=sum(r.shared for r in by_day),
    )
    return SignupReport(since=since.date().isoformat(), totals=total, by_day=by_day, by_source=by_source)
