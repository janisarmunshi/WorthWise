"""Just-in-time provisioning and household bootstrap.

On first login CountPanda maps the authYantra ``sub`` to a local ``app_user`` row (creating it if
absent). Creating a household (bound to one authYantra organization) seeds its data key,
currencies, the owner's membership and the standard chart of accounts. Roles and permissions are
not stored here: they come from the access token.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import generate_dek, wrap_dek
from app.core.db import set_rls_context
from app.core.security import TokenClaims
from app.db.seed import PAYMENT_CODES, CURRENCY_SEED, OPENING_CODE, PERSONAL_COA_TEMPLATE
from app.models.account import Account
from app.models.currency import Currency
from app.models.enums import MemberRelationship, MemberStatus
from app.models.household import Household, HouseholdMember
from app.models.user import AppUser


async def get_or_create_user(session: AsyncSession, claims: TokenClaims) -> AppUser:
    """Return the local user for the token's subject, creating/refreshing it as needed.

    Race-safe: two concurrent first requests for the same subject both ``INSERT ... ON CONFLICT
    DO NOTHING``; the loser waits for the winner's commit and then selects the winner's row.
    """
    stmt = select(AppUser).where(AppUser.auth_subject == claims.subject)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        await session.execute(
            pg_insert(AppUser)
            .values(
                auth_subject=claims.subject,
                email=claims.email,
                email_verified=claims.email_verified,
                phone=claims.phone_number,
                display_name=claims.name,
                avatar_url=claims.picture,
            )
            .on_conflict_do_nothing(index_elements=[AppUser.auth_subject])
        )
        return (await session.execute(stmt)).scalar_one()

    # Keep the local mirror in sync with the IdP on each login (cheap, idempotent).
    user.email = claims.email or user.email
    user.email_verified = claims.email_verified or user.email_verified
    user.phone = claims.phone_number or user.phone
    user.display_name = claims.name or user.display_name
    user.avatar_url = claims.picture or user.avatar_url
    return user


async def ensure_currencies(session: AsyncSession) -> None:
    """Idempotently seed the currency catalog (global, not household-scoped)."""
    existing = set(
        (await session.execute(select(Currency.code))).scalars().all()
    )
    missing = [
        {"code": code, "name": name, "symbol": symbol, "decimals": decimals}
        for code, name, symbol, decimals in CURRENCY_SEED
        if code not in existing
    ]
    if missing:
        # ON CONFLICT: two first-ever households created concurrently must not collide here.
        await session.execute(
            pg_insert(Currency).values(missing).on_conflict_do_nothing(index_elements=["code"])
        )


async def create_household(
    session: AsyncSession,
    *,
    owner: AppUser,
    name: str,
    base_currency: str | None,
    auth_org_id: uuid.UUID,
) -> Household:
    """Create the household for authYantra org ``auth_org_id``: DEK, owner membership, COA.

    ``base_currency`` is ``None`` for an organisation created on first sign-in: there is no
    system-wide default, so the owner picks it on first use.
    ``auth_org_id`` is required and unique; a concurrent creator for the same org gets an
    ``IntegrityError`` on flush (callers wrap this in a savepoint, see ``app.api.deps``).
    The caller must have set ``app.current_user`` to ``owner.id`` (household WITH CHECK).
    """
    await ensure_currencies(session)

    household = Household(
        name=name,
        owner_user_id=owner.id,
        base_currency=base_currency.upper() if base_currency else None,
        auth_org_id=auth_org_id,
        wrapped_dek=wrap_dek(generate_dek()),
    )
    session.add(household)
    await session.flush()

    # Re-scope the RLS context to the just-created household so the seeded rows below satisfy the
    # household_id WITH CHECK policies. (At request start there was no active household yet.)
    await set_rls_context(session, household_id=str(household.id), user_id=str(owner.id))

    session.add(
        HouseholdMember(
            household_id=household.id,
            user_id=owner.id,
            role_id=None,
            org_role="owner",
            relationship_type=MemberRelationship.owner,
            status=MemberStatus.active,
            can_view_shadow=True,
        )
    )

    seed_coa(session, household_id=household.id, base_currency=household.base_currency)

    if owner.default_household_id is None:
        owner.default_household_id = household.id
    if owner.default_currency is None:
        owner.default_currency = household.base_currency

    # Flush the seeded HouseholdMember/Account rows under this household's own RLS context now,
    # rather than leaving them pending — an autoflush triggered later by a caller that has since
    # changed (or cleared) app.current_household would otherwise insert them under the wrong
    # context and violate RLS.
    await session.flush()

    return household


def seed_coa(session: AsyncSession, *, household_id, base_currency: str | None) -> None:
    """Apply the Personal COA template to a household, wiring up parent relationships by code."""
    code_to_account: dict[str, Account] = {}
    # First pass: create all accounts (parents resolved in a second pass after flush is not
    # required because we link objects directly).
    for code, acc_name, acc_type, normal_balance, _parent in PERSONAL_COA_TEMPLATE:
        account = Account(
            household_id=household_id,
            code=code,
            name=acc_name,
            type=acc_type,
            normal_balance=normal_balance,
            currency=None,  # multi-currency by default
            # 3100 Opening Balance carries every opening entry's offset (app.services.opening).
            system_locked=code == OPENING_CODE,
            is_cash=code in PAYMENT_CODES,
        )
        code_to_account[code] = account
        session.add(account)

    # Second pass: link parents (SQLAlchemy resolves the FK on flush via the relationship/id).
    for code, _n, _t, _nb, parent_code in PERSONAL_COA_TEMPLATE:
        if parent_code:
            child = code_to_account[code]
            parent = code_to_account[parent_code]
            child.parent = parent  # backref defined on Account.children
