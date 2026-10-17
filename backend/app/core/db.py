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
