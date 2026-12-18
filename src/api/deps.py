"""API dependency injection hooks for authentication, authorization, and rate limiting."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, HTTPException, Request, status


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str  # public, subscriber, analyst, admin
    scopes: frozenset[str]


def get_current_principal(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> Principal:
    """Resolve caller principal. Phase 11 plugs salted-hash API key & token verification here."""
    verifier = getattr(request.app.state, "api_key_verifier", None)
    if x_api_key and verifier is not None:
        principal: Principal | None = verifier(x_api_key)
        if principal is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or revoked API key.",
            )
        return principal
    return Principal(subject="anonymous", role="public", scopes=frozenset({"read"}))


def require_role(*allowed_roles: str) -> Any:
    """Dependency factory enforcing server-side RBAC."""

    def _dep(principal: Principal = Depends(get_current_principal)) -> Principal:  # noqa: B008
        if principal.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions.",
            )
        return principal

    return _dep


def rate_limit_check(request: Request) -> None:
    """Rate limit hook; Phase 11 attaches sliding-window limiter on app.state.rate_limiter."""
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is not None:
        client_ip = request.client.host if request.client else "unknown"
        limiter.check_or_raise(key=f"ip:{client_ip}", route=request.url.path)


def is_production() -> bool:
    return os.environ.get("APP_ENV", "development").lower() == "production"
