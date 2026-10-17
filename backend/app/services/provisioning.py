"""Just-in-time provisioning and household bootstrap.

On first login WorthWise maps the authYantra ``sub`` to a local ``app_user`` row (creating it if
absent). Creating a household seeds its data key, default roles, currencies, and the standard
chart of accounts.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import generate_dek, wrap_dek
from app.core.db import set_rls_context
from app.core.security import TokenClaims
from app.db.seed import (
    CURRENCY_SEED,
    DEFAULT_ROLES,
    PERSONAL_COA_TEMPLATE,
)
from app.models.account import Account
from app.models.currency import Currency
from app.models.enums import MemberRelationship, MemberStatus
from app.models.household import Household, HouseholdMember, Role
from app.models.user import AppUser


async def get_or_create_user(session: AsyncSession, claims: TokenClaims) -> AppUser:
    """Return the local user for the token's subject, creating/refreshing it as needed."""
    result = await session.execute(
        select(AppUser).where(AppUser.auth_subject == claims.subject)
    )
    user = result.scalar_one_or_none()
    if user is None:
        user = AppUser(
            auth_subject=claims.subject,
            email=claims.email,
            email_verified=claims.email_verified,
            phone=claims.phone_number,
            display_name=claims.name,
            avatar_url=claims.picture,
        )
        session.add(user)
        await session.flush()
        return user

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
    for code, name, symbol, decimals in CURRENCY_SEED:
        if code not in existing:
            session.add(Currency(code=code, name=name, symbol=symbol, decimals=decimals))


async def create_household(
    session: AsyncSession,
    *,
    owner: AppUser,
    name: str,
    base_currency: str,
    auth_org_id: uuid.UUID | None = None,
) -> Household:
    """Create a household with its DEK, default roles, owner membership, and seeded COA.

    ``base_currency`` is required — there is no system-wide default (see design decision).
    """
    await ensure_currencies(session)

    household = Household(
        name=name,
        owner_user_id=owner.id,
        base_currency=base_currency.upper(),
        auth_org_id=auth_org_id or uuid.uuid4(),
        wrapped_dek=wrap_dek(generate_dek()),
    )
    session.add(household)
    await session.flush()

    # Re-scope the RLS context to the just-created household so the seeded rows below satisfy the
    # household_id WITH CHECK policies. (At request start there was no active household yet.)
    await set_rls_context(session, household_id=str(household.id), user_id=str(owner.id))

    # Seed default roles and capture the Owner role for the owner membership.
    owner_role: Role | None = None
    for role_name, is_system, perms in DEFAULT_ROLES:
        role = Role(
            household_id=household.id,
            name=role_name,
            is_system=is_system,
            permissions=list(perms),
        )
        session.add(role)
        if role_name == "Owner":
            owner_role = role
    await session.flush()

    session.add(
        HouseholdMember(
            household_id=household.id,
            user_id=owner.id,
            role_id=owner_role.id if owner_role else None,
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


def seed_coa(session: AsyncSession, *, household_id, base_currency: str) -> None:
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
            system_locked=False,
        )
        code_to_account[code] = account
        session.add(account)

    # Second pass: link parents (SQLAlchemy resolves the FK on flush via the relationship/id).
    for code, _n, _t, _nb, parent_code in PERSONAL_COA_TEMPLATE:
        if parent_code:
            child = code_to_account[code]
            parent = code_to_account[parent_code]
            child.parent = parent  # backref defined on Account.children
