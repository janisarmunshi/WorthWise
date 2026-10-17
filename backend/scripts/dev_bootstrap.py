"""Dev-only bootstrap: create all tables and install RLS policies in one shot.

Convenient for local development before the first Alembic migration exists. **Not** for
production — use Alembic migrations there.

    uv run python -m scripts.dev_bootstrap
"""

from __future__ import annotations

import asyncio

from sqlalchemy import text

import app.models  # noqa: F401  (register all tables on Base.metadata)
from app.core.db import engine
from app.db.base import Base
from app.db.rls import all_rls_statements


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for stmt in all_rls_statements():
            await conn.execute(text(stmt))
    print("✓ tables created and RLS policies installed")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
