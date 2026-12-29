"""An unexpected server error still carries the security headers and says nothing about the cause."""
import httpx
import pytest

from app.main import SECURITY_HEADERS, create_app


@pytest.mark.asyncio
async def test_an_unexpected_error_carries_the_security_headers():
    app = create_app()

    @app.get("/boom-for-test")
    async def boom():
        raise RuntimeError("secret internal detail")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/boom-for-test")
    assert r.status_code == 500
    for name, value in SECURITY_HEADERS.items():
        assert r.headers.get(name) == value, name
    assert "secret internal detail" not in r.text


@pytest.mark.asyncio
async def test_an_unexpected_error_lets_the_app_read_it():
    """The site's own pages get the CORS header on a 500 too, so the browser shows a server error,
    not a network error."""
    from app.core.config import settings

    app = create_app()

    @app.get("/boom-for-test")
    async def boom():
        raise RuntimeError("secret internal detail")

    origin = settings.cors_origins[0]
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.get("/boom-for-test", headers={"Origin": origin})
    assert r.status_code == 500
    assert r.headers.get("access-control-allow-origin") == origin
    assert r.headers.get("X-Content-Type-Options") == SECURITY_HEADERS["X-Content-Type-Options"]
    assert "secret internal detail" not in r.text


@pytest.mark.asyncio
async def test_a_preflight_carries_the_security_headers():
    from app.core.config import settings

    app = create_app()
    origin = settings.cors_origins[0]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        r = await c.options(
            "/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
        )
    assert r.headers.get("access-control-allow-origin") == origin
    for name, value in SECURITY_HEADERS.items():
        assert r.headers.get(name) == value, name
