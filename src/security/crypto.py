"""AES-256-GCM phone encryption, keyed HMAC lookup, and log masking."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def _get_aes_key() -> bytes:
    raw = os.environ.get("PHONE_ENCRYPTION_KEY", "")
    if not raw:
        if os.environ.get("APP_ENV", "development") == "production":
            raise ValueError("PHONE_ENCRYPTION_KEY must be set in production")
        raw = "0" * 64
    try:
        key = bytes.fromhex(raw)
        if len(key) == 32:
            return key
    except ValueError:
        pass
    return hashlib.sha256(raw.encode("utf-8")).digest()


def _get_hmac_key() -> bytes:
    raw = os.environ.get("PHONE_HMAC_KEY", "")
    if not raw:
        if os.environ.get("APP_ENV", "development") == "production":
            raise ValueError("PHONE_HMAC_KEY must be set in production")
        raw = "dev-phone-hmac-key"
    return raw.encode("utf-8")


def phone_hmac(phone: str) -> str:
    """Compute deterministic keyed HMAC-SHA256 for phone lookup without storing plaintext."""
    normalized = phone.strip().replace(" ", "")
    return hmac.new(_get_hmac_key(), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def encrypt_phone(phone: str) -> str:
    """Encrypt phone number using AES-256-GCM with a random 96-bit nonce."""
    aes = AESGCM(_get_aes_key())
    nonce = secrets.token_bytes(12)
    ct = aes.encrypt(nonce, phone.strip().encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_phone(token: str) -> str:
    """Decrypt AES-256-GCM encrypted phone token."""
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ct = raw[:12], raw[12:]
    aes = AESGCM(_get_aes_key())
    return aes.decrypt(nonce, ct, None).decode("utf-8")


def mask_phone(phone: str) -> str:
    """Mask phone number for safe logging (never log full PII)."""
    s = phone.strip()
    if len(s) <= 6:
        return "***"
    return f"{s[:5]}****{s[-3:]}"
