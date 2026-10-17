"""WorthWise FastAPI application entrypoint."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import ORJSONResponse

from app.api.v1.router import api_router
from app.core.config import settings


def create_app() -> FastAPI:
    if settings.is_production and settings.dev_auth_bypass:
        raise RuntimeError("WW_DEV_AUTH_BYPASS must be false in production")

    app = FastAPI(
        title="WorthWise API",
        version="0.1.0",
        description="Multi-project personal finance management. Identity delegated to authYantra.",
        default_response_class=ORJSONResponse,
        docs_url="/docs",
        openapi_url="/openapi.json",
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
    return app


app = create_app()
