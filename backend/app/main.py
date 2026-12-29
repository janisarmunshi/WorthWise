"""CountPanda FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse, PlainTextResponse

from app.api.v1.router import api_router
from app.api.webhooks import router as webhooks_router
from app.core.config import settings

logger = logging.getLogger(__name__)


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


# sent with every API response (nginx adds the web pages' own)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
}


def create_app() -> FastAPI:
    if settings.dev_auth_bypass and not settings.dev_auth_enabled:
        raise RuntimeError("WW_DEV_AUTH_BYPASS works only with WW_ENV=development or test")
    public_docs = not settings.is_production

    app = FastAPI(
        title="CountPanda API",
        version="0.1.0",
        description="Multi-project personal finance management. Identity delegated to authYantra.",
        default_response_class=ORJSONResponse,
        docs_url="/docs" if public_docs else None,
        redoc_url="/redoc" if public_docs else None,
        openapi_url="/openapi.json" if public_docs else None,
        lifespan=lifespan,
    )

    # Order, innermost first: errors become a plain 500, then CORS, then the security headers, so
    # a 500 and a preflight both carry every header.
    @app.middleware("http")
    async def plain_errors(request, call_next):
        try:
            return await call_next(request)
        except Exception:
            # an unexpected error: answered here (not by the outer error handler) so it carries the
            # headers too, with nothing about the cause
            logger.exception("unhandled error on %s %s", request.method, request.url.path)
            return PlainTextResponse("Internal Server Error", status_code=500)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "env": settings.env}

    app.include_router(api_router, prefix=settings.api_prefix)
    # Server-to-server, HMAC-signed, no bearer auth; deliberately outside the versioned API.
    app.include_router(webhooks_router, prefix="/webhooks/authyantra")
    return app


app = create_app()
