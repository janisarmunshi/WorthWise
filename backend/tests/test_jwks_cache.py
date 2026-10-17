"""R34: JWKSCache forces a refresh on an unknown kid at most once per 30 s."""

from __future__ import annotations

from app.core import security


class _Resp:
    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return {"keys": []}


def test_forced_refresh_is_rate_limited(monkeypatch):
    now = [1000.0]
    calls: list[str] = []
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(security.httpx, "get", lambda url, timeout: calls.append(url) or _Resp())

    cache = security.JWKSCache("https://ay.test/jwks", ttl_seconds=3600)
    cache.get()
    assert len(calls) == 1  # initial fetch

    for _ in range(50):  # attacker floods unknown kids
        cache.get(force=True)
    assert len(calls) == 1, "forced refresh within 30 s of the last fetch must be skipped"

    now[0] += 29.9
    cache.get(force=True)
    assert len(calls) == 1

    now[0] += 0.2  # 30.1 s after the last fetch
    cache.get(force=True)
    cache.get(force=True)
    assert len(calls) == 2


def test_ttl_expiry_still_refreshes(monkeypatch):
    now = [0.0]
    calls: list[str] = []
    monkeypatch.setattr(security.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(security.httpx, "get", lambda url, timeout: calls.append(url) or _Resp())
    cache = security.JWKSCache("https://ay.test/jwks", ttl_seconds=60)
    cache.get()
    now[0] += 61
    cache.get()
    assert len(calls) == 2
