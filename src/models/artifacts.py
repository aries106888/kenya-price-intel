"""Signed native LightGBM artifact management (no pickle)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import lightgbm as lgb


class ArtifactVerificationError(ValueError):
    """Raised when a model manifest or artifact fails signature or SHA-256 verification."""


def get_signing_key(explicit_key: str | None = None) -> bytes:
    """Return HMAC signing key from argument or MODEL_SIGNING_KEY env var."""
    key = explicit_key or os.environ.get("MODEL_SIGNING_KEY", "")
    if not key:
        if os.environ.get("APP_ENV", "development") == "production":
            raise ArtifactVerificationError("MODEL_SIGNING_KEY must be set in production")
        key = "dev-local-insecure-signing-key-change-in-prod"
    return key.encode("utf-8")


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_payload_bytes(payload: dict[str, Any]) -> bytes:
    body = {k: v for k, v in payload.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def write_signed_manifest(
    *,
    version: str,
    artifacts: dict[str, Path],
    metrics: dict[str, Any],
    data_snapshot_sha256: str,
    manifest_path: Path = Path("models/manifest.json"),
    signing_key: str | None = None,
) -> dict[str, Any]:
    """Write models/manifest.json with per-file SHA-256 hashes and an HMAC-SHA256 signature."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_entries: dict[str, dict[str, str]] = {}
    for name, path in sorted(artifacts.items()):
        artifact_entries[name] = {
            "path": path.as_posix(),
            "sha256": sha256_file(path),
        }

    payload: dict[str, Any] = {
        "version": version,
        "created_at": datetime.now(UTC).isoformat(),
        "data_snapshot_sha256": data_snapshot_sha256,
        "metrics": metrics,
        "artifacts": artifact_entries,
    }
    key_bytes = get_signing_key(signing_key)
    sig = hmac.new(key_bytes, _canonical_payload_bytes(payload), hashlib.sha256).hexdigest()
    payload["signature"] = sig

    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, manifest_path)
    return payload


def verify_manifest(
    manifest_path: Path = Path("models/manifest.json"),
    signing_key: str | None = None,
) -> dict[str, Any]:
    """Verify manifest HMAC signature and return parsed manifest."""
    if not manifest_path.is_file():
        raise ArtifactVerificationError(f"Manifest not found: {manifest_path}")
    payload: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    sig = str(payload.get("signature", ""))
    if not sig:
        raise ArtifactVerificationError("Manifest missing HMAC signature")

    key_bytes = get_signing_key(signing_key)
    expected = hmac.new(key_bytes, _canonical_payload_bytes(payload), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise ArtifactVerificationError("Manifest HMAC signature verification failed")
    return payload


def verify_and_load_booster(
    artifact_key: str,
    *,
    manifest_path: Path = Path("models/manifest.json"),
    signing_key: str | None = None,
) -> lgb.Booster:
    """Verify manifest signature and artifact SHA-256 before loading native LightGBM model."""
    manifest = verify_manifest(manifest_path, signing_key=signing_key)
    entry = manifest.get("artifacts", {}).get(artifact_key)
    if not entry:
        raise ArtifactVerificationError(f"Artifact {artifact_key!r} not listed in manifest")

    model_path = Path(entry["path"])
    if not model_path.is_file():
        raise ArtifactVerificationError(f"Model file missing: {model_path}")

    actual_hash = sha256_file(model_path)
    if not hmac.compare_digest(actual_hash, str(entry["sha256"])):
        raise ArtifactVerificationError(
            f"Artifact {artifact_key!r} SHA-256 mismatch (possible tampering)"
        )

    return lgb.Booster(model_file=str(model_path))
