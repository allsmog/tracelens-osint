"""API authentication and per-key rate limiting.

Authentication is API-key based (``X-API-Key`` header or ``Authorization:
Bearer``). When no keys are configured the API runs open (for local
development) but every request is attributed to the ``anonymous`` actor and a
warning is logged at startup. A simple fixed-window in-memory limiter enforces a
per-key request budget — one of the hosted guardrails called for in the vision.
"""

from __future__ import annotations

import hmac
import threading
import time

from fastapi import Header, HTTPException, Request, status

from tracelens.config import Settings


def resolve_api_key(
    x_api_key: str | None,
    authorization: str | None,
) -> str | None:
    """Extract an API key from the ``X-API-Key`` or ``Authorization`` header."""
    if x_api_key:
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _key_matches(candidate: str, configured: tuple[str, ...]) -> bool:
    return any(hmac.compare_digest(candidate, key) for key in configured)


class RateLimiter:
    """Fixed-window per-key request limiter (in-memory).

    Counts are kept only for the current one-minute window; when the window
    rolls over the whole table is dropped, so memory cannot grow without bound
    even under key/IP rotation.
    """

    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._lock = threading.Lock()
        self._window = 0
        self._counts: dict[str, int] = {}

    def check(self, key: str) -> bool:
        """Return ``True`` if the request is allowed, ``False`` if over budget."""
        if self.per_minute <= 0:
            return True
        window = int(time.time() // 60)
        with self._lock:
            if window != self._window:
                self._window = window
                self._counts.clear()
            count = self._counts.get(key, 0)
            if count >= self.per_minute:
                return False
            self._counts[key] = count + 1
        return True


async def authenticate(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None),
) -> str:
    """FastAPI dependency: authenticate the request and enforce rate limits.

    Returns the resolved actor identity (the API key, or ``"anonymous"``).
    """
    settings: Settings = request.app.state.settings
    limiter: RateLimiter = request.app.state.rate_limiter

    if settings.api_keys:
        candidate = resolve_api_key(x_api_key, authorization)
        if not candidate or not _key_matches(candidate, settings.api_keys):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or invalid API key.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        # Identify the actor by a stable, non-secret prefix of the key.
        actor = f"key:{candidate[:6]}"
    else:
        # Unauthenticated mode: bucket rate limits per client IP so one noisy
        # client can't exhaust a single shared "anonymous" budget for everyone.
        client_host = request.client.host if request.client else "unknown"
        actor = f"anon:{client_host}"

    if not limiter.check(actor):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded.",
        )
    return actor
