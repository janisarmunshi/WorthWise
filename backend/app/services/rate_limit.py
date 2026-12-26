"""Request limits: a sliding window per bucket and per person, organisation or visitor address.

Counts are kept in memory. The API runs as a single process, so one count is the whole picture; a
restart starts every count again, which only ever lets someone in sooner.
"""
from __future__ import annotations

import math
import time
from collections import deque

from fastapi import HTTPException, Request, status

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# bucket: (requests allowed, per this many seconds)
LIMITS: dict[str, tuple[int, int]] = {
    "import": (30, HOUR),          # statement previews, per person
    "export": (10, HOUR),          # full exports and restores, per person
    "search": (120, MINUTE),       # per person
    "nominee-change": (20, DAY),   # adding, changing, telling, refusing, removing; per organisation
    "nominee-mail": (20, DAY),     # emails about nominees; per organisation
    "invite": (20, DAY),           # member invitations, per organisation
    "borrower": (60, HOUR),        # the public borrower page, per visitor address
}
MAX_IMPORT_ROWS = 5000

# nginx on the same machine passes the visitor's address; from anywhere else the header is ignored
TRUSTED_PROXIES = frozenset({"127.0.0.1", "::1"})

_hits: dict[tuple[str, str], deque[float]] = {}


def _now() -> float:
    return time.monotonic()


def _wait_text(seconds: int) -> str:
    if seconds < 2 * HOUR:
        minutes = max(1, math.ceil(seconds / MINUTE))
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours = math.ceil(seconds / HOUR)
    return f"{hours} hours"


def hit(bucket: str, who: object) -> None:
    """Count one request for ``who`` in ``bucket``; 429 once the allowance is used up."""
    allowed, window = LIMITS[bucket]
    now = _now()
    seen = _hits.setdefault((bucket, str(who)), deque())
    while seen and seen[0] <= now - window:
        seen.popleft()
    if len(seen) >= allowed:
        wait = max(1, math.ceil(seen[0] + window - now)) if seen else window
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many requests. Try again in {_wait_text(wait)}.",
            headers={"Retry-After": str(wait)},
        )
    seen.append(now)


def client_address(request: Request) -> str:
    """The visitor's address: nginx's ``X-Real-IP`` when the request came through it."""
    host = request.client.host if request.client else ""
    if host in TRUSTED_PROXIES:
        forwarded = (request.headers.get("x-real-ip") or "").strip()
        if forwarded:
            return forwarded
    return host or "unknown"


def reset() -> None:
    """Forget every count (tests)."""
    _hits.clear()
