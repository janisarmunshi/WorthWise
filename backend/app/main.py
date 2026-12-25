"""CountPanda FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse

from app.api.v1.router import api_router
from app.api.webhooks import router as webhooks_router
from app.core.config import settings


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Run the recurring-entries timer for as long as the server is up."""
    task = None
    if settings.recurring_interval_seconds > 0:
        from app.services.recurring_worker import run_forever

        task = asyncio.create_task(run_forever())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()


def create_app() -> FastAPI:
    if settings.is_production and settings.dev_auth_bypass:
        raise RuntimeError("WW_DEV_AUTH_BYPASS must be false in production")

    app = FastAPI(
        title="CountPanda API",
        version="0.1.0",
        description="Multi-project personal finance management. Identity delegated to authYantra.",
        default_response_class=ORJSONResponse,
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "env": settings.env}

    app.include_router(api_router, prefix=settings.api_prefix)
    # Server-to-server, HMAC-signed, no bearer auth; deliberately outside the versioned API.
    app.include_router(webhooks_router, prefix="/webhooks/authyantra")
    return app


app = create_app()
