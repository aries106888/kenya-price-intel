"""Webhook signature verification (constant-time) and timestamp/nonce replay protection."""

from __future__ import annotations

import hashlib
import hmac
import time


class WebhookSecurityError(ValueError):
    """Raised on missing, invalid, expired, or replayed webhook signatures."""


class WebhookVerifier:
    """Verify HMAC-SHA256 webhook signatures with replay window and nonce tracking."""

    def __init__(self, secret: str, max_age_seconds: int = 300) -> None:
        if not secret:
            raise ValueError("Webhook secret must not be empty")
        self.secret = secret.encode("utf-8")
        self.max_age_seconds = max_age_seconds
        self._seen_nonces: dict[str, int] = {}

    def verify(
        self,
        *,
        payload: bytes,
        signature_hex: str,
        timestamp: int,
        nonce: str,
        now_ts: int | None = None,
    ) -> None:
        now = int(time.time()) if now_ts is None else now_ts
        if abs(now - timestamp) > self.max_age_seconds:
            raise WebhookSecurityError("Webhook timestamp outside allowed replay window")

        # Prune expired nonces
        cutoff = now - self.max_age_seconds
        expired = [k for k, ts in self._seen_nonces.items() if ts < cutoff]
        for k in expired:
            del self._seen_nonces[k]

        if not nonce or nonce in self._seen_nonces:
            raise WebhookSecurityError("Duplicate or missing webhook nonce (replay rejected)")

        signed_msg = f"{timestamp}.{nonce}.".encode() + payload
        expected = hmac.new(self.secret, signed_msg, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature_hex.lower(), expected):
            raise WebhookSecurityError("Invalid webhook signature")

        self._seen_nonces[nonce] = timestamp
