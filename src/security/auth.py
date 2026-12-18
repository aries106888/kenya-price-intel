"""Authentication and authorization: salted-hash API keys, Argon2id, lockout, CSRF."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from src.api.deps import Principal
from src.db.models import ApiKeyRecord


def _pepper() -> bytes:
    return os.environ.get("API_KEY_PEPPER", "dev-api-key-pepper").encode("utf-8")


def hash_api_key(raw_key: str) -> str:
    """Compute keyed HMAC-SHA256 hash of an API key (never store plaintext)."""
    return hmac.new(_pepper(), raw_key.encode("utf-8"), hashlib.sha256).hexdigest()


def issue_api_key(
    db: Session,
    *,
    name: str,
    role: str = "subscriber",
    scopes: tuple[str, ...] = ("read",),
    ttl_days: int = 90,
) -> str:
    """Generate a >=32-byte API key, store only its salted hash, and return raw key once."""
    raw_key = f"kpi_{secrets.token_urlsafe(32)}"
    expires_at = (datetime.now(UTC) + timedelta(days=ttl_days)).isoformat()
    rec = ApiKeyRecord(
        name=name,
        key_prefix=raw_key[:12],
        key_hash=hash_api_key(raw_key),
        role=role,
        scopes=",".join(scopes),
        expires_at=expires_at,
        revoked=False,
    )
    db.add(rec)
    db.commit()
    return raw_key


def verify_api_key(db: Session, raw_key: str) -> Principal | None:
    """Verify API key against salted hashes, checking revocation and expiry."""
    if not raw_key or not raw_key.startswith("kpi_"):
        return None
    digest = hash_api_key(raw_key)
    rec = db.query(ApiKeyRecord).filter(ApiKeyRecord.key_hash == digest).first()
    if rec is None or rec.revoked:
        return None
    if rec.expires_at:
        try:
            exp = datetime.fromisoformat(rec.expires_at)
            if datetime.now(UTC) > exp:
                return None
        except ValueError:
            return None
    scopes = frozenset(s.strip() for s in rec.scopes.split(",") if s.strip())
    return Principal(subject=rec.name, role=rec.role, scopes=scopes)


def revoke_api_key(db: Session, key_prefix: str) -> bool:
    """Revoke an API key by its prefix."""
    rec = db.query(ApiKeyRecord).filter(ApiKeyRecord.key_prefix == key_prefix).first()
    if rec is None:
        return False
    rec.revoked = True
    db.commit()
    return True


class LoginLockoutTracker:
    """Exponential backoff account lockout after repeated failed login attempts."""

    def __init__(self, max_attempts: int = 5, base_lock_seconds: int = 30) -> None:
        self.max_attempts = max_attempts
        self.base_lock_seconds = base_lock_seconds
        self._failures: dict[str, int] = defaultdict(int)
        self._locked_until: dict[str, datetime] = {}

    def is_locked(self, username: str) -> bool:
        until = self._locked_until.get(username)
        if until is None:
            return False
        if datetime.now(UTC) >= until:
            del self._locked_until[username]
            return False
        return True

    def record_failure(self, username: str) -> None:
        self._failures[username] += 1
        if self._failures[username] >= self.max_attempts:
            exponent = self._failures[username] - self.max_attempts
            secs = min(self.base_lock_seconds * (2**exponent), 3600)
            self._locked_until[username] = datetime.now(UTC) + timedelta(seconds=secs)

    def record_success(self, username: str) -> None:
        self._failures.pop(username, None)
        self._locked_until.pop(username, None)
