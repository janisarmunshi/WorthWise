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
