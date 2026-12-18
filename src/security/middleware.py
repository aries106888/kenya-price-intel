"""API security middleware: sliding-window rate limiting, body size cap, and security headers."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter with stricter limits for expensive routes."""

    def __init__(
        self,
        *,
        default_limit: int = 60,
        expensive_limit: int = 20,
        window_seconds: int = 60,
    ) -> None:
        self.default_limit = default_limit
        self.expensive_limit = expensive_limit
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check_or_raise(self, *, key: str, route: str) -> None:
        now = time.monotonic()
        limit = (
            self.expensive_limit
            if route.startswith(("/forecast", "/advice"))
            else self.default_limit
        )
        bucket = f"{key}:{route}"
        q = self._hits[bucket]
        cutoff = now - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry later.",
            )
        q.append(now)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach OWASP security headers and enforce request body size cap."""

    def __init__(self, app, max_body_bytes: int = 262_144) -> None:
        super().__init__(app)
        self.max_body_bytes = max_body_bytes

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        content_length = request.headers.get("content-length")
        if (
            content_length
            and content_length.isdigit()
            and int(content_length) > self.max_body_bytes
        ):
            return Response(
                content='{"detail":"Request payload too large."}',
                status_code=413,
                media_type="application/json",
            )

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
            if request.url.path == "/architecture"
            else "default-src 'self'; frame-ancestors 'none'"
        )
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response
