"""Async database engine, session factory, and per-request Row-Level Security context.

Every tenant-scoped table carries a ``household_id``. Postgres RLS policies (see the migrations)
read two GUCs that we set per transaction:

    SET LOCAL app.current_household = '<uuid>';
    SET LOCAL app.current_user      = '<uuid>';

``session_scope`` / the FastAPI dependency set these so a query bug can never leak across
households. ``SET LOCAL`` is scoped to the surrounding transaction, so the value is automatically
cleared at commit/rollback.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

engine: AsyncEngine = create_async_engine(
    settings.database_url,
    echo=settings.db_echo,
    pool_pre_ping=True,
    future=True,
)

SessionFactory = async_sessionmaker(
    engine,
    expire_on_commit=False,
    class_=AsyncSession,
)

# System engine: used ONLY for the read-only household lookup by ``auth_org_id`` (and its
# re-select after a creation race) in ``app.api.deps``. In production it connects as a BYPASSRLS
# role, because under the RLS app role a household is invisible to a member on their first
# request and to an acting-as product admin. Never use it for request work.
system_engine: AsyncEngine = create_async_engine(
    settings.system_database_url or settings.database_url,
    echo=settings.db_echo,
    pool_pre_ping=True,
    future=True,
)

SystemSessionFactory = async_sessionmaker(
    system_engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


_system_role_verified = False


@asynccontextmanager
async def system_session() -> AsyncIterator[AsyncSession]:
    """Short read-only session on the system (RLS-bypassing) connection.

    On first use, verifies the connected role really bypasses RLS. A role subject to the policies
    would see no households at all (no GUCs are set here), which would surface later as duplicate
    creation attempts and confusing 500s, so fail fast with a configuration error instead.
    """
    global _system_role_verified
    async with SystemSessionFactory() as session:
        async with session.begin():
            await session.execute(text("SET TRANSACTION READ ONLY"))
            if not _system_role_verified:
                bypass = (
                    await session.execute(
                        text(
                            "SELECT rolsuper OR rolbypassrls FROM pg_roles "
                            "WHERE rolname = current_user"
                        )
                    )
                ).scalar()
                if not bypass:
                    raise RuntimeError(
                        "WW_SYSTEM_DATABASE_URL (or WW_DATABASE_URL when unset) must connect as a "
                        "BYPASSRLS or superuser role for the household-by-organization lookup"
                    )
                _system_role_verified = True
            yield session


async def check_layout_writer(session: AsyncSession) -> None:
    """Refuse to write layouts unless the role bypasses RLS and cannot write the books.

    A superuser (the test database) is allowed; in production the system role must be the narrow one.
    """
    row = (
        await session.execute(
            text(
                "SELECT rolsuper, rolbypassrls, has_table_privilege(current_user, 'public.account', 'UPDATE') "
                "OR has_table_privilege(current_user, 'public.\"transaction\"', 'INSERT') "
                "FROM pg_roles WHERE rolname = current_user"
            )
        )
    ).one()
    superuser, bypass, writes_books = row
    if not superuser and (not bypass or writes_books):
        raise RuntimeError(
            "the system role must bypass RLS and may write only statement_layout to review statement layouts"
        )


@asynccontextmanager
async def system_layout_session() -> AsyncIterator[AsyncSession]:
    """A writable session on the system role, ONLY for the platform admin's statement layout review.

    The role is granted INSERT and UPDATE on ``statement_layout`` and nothing else (see migration
    0038), so this session can share, decline, edit or withdraw a layout and write nothing more.
    Callers check the product-admin claim first.
    """
    async with SystemSessionFactory() as session:
        async with session.begin():
            await check_layout_writer(session)
            yield session


async def set_rls_context(
    session: AsyncSession,
    *,
    household_id: str | None,
    user_id: str | None,
) -> None:
    """Apply the RLS GUCs for the current request's tenant + actor.

    Uses ``set_config(key, value, is_local=true)`` which is transaction-local and parameterizable
    (plain ``SET LOCAL`` does not accept bind parameters).
    """
    await session.execute(
        text("SELECT set_config('app.current_household', :hh, true)"),
        {"hh": str(household_id) if household_id else ""},
    )
    await session.execute(
        text("SELECT set_config('app.current_user', :uid, true)"),
        {"uid": str(user_id) if user_id else ""},
    )


@asynccontextmanager
async def session_scope(
    *,
    household_id: str | None = None,
    user_id: str | None = None,
) -> AsyncIterator[AsyncSession]:
    """Context-managed session with RLS context applied and commit/rollback handling."""
    async with SessionFactory() as session:
        async with session.begin():
            await set_rls_context(session, household_id=household_id, user_id=user_id)
            yield session
