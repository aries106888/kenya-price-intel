"""Tamper-evident hash-chained audit log for sensitive admin and ML actions."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from src.db.models import AuditLog


def _compute_entry_hash(
    *,
    timestamp: str,
    actor: str,
    action: str,
    target: str,
    reason: str,
    prev_hash: str,
) -> str:
    canonical = f"{timestamp}|{actor}|{action}|{target}|{reason}|{prev_hash}".encode()
    return hashlib.sha256(canonical).hexdigest()


def append_audit_log(
    db: Session,
    *,
    actor: str,
    action: str,
    target: str,
    reason: str,
) -> AuditLog:
    """Append a hash-chained audit entry linked to the previous entry's hash."""
    last = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    prev_hash = last.entry_hash if last is not None else "0" * 64
    ts = datetime.now(UTC).isoformat()
    entry_hash = _compute_entry_hash(
        timestamp=ts,
        actor=actor,
        action=action,
        target=target,
        reason=reason,
        prev_hash=prev_hash,
    )
    row = AuditLog(
        timestamp=ts,
        actor=actor,
        action=action,
        target=target,
        reason=reason,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def verify_audit_chain(db: Session) -> tuple[bool, str]:
    """Verify integrity of the entire audit log hash chain."""
    rows = db.query(AuditLog).order_by(AuditLog.id.asc()).all()
    expected_prev = "0" * 64
    for row in rows:
        if not hmac.compare_digest(row.prev_hash, expected_prev):
            return False, f"Broken prev_hash link at audit id={row.id}"
        recomputed = _compute_entry_hash(
            timestamp=row.timestamp,
            actor=row.actor,
            action=row.action,
            target=row.target,
            reason=row.reason,
            prev_hash=row.prev_hash,
        )
        if not hmac.compare_digest(row.entry_hash, recomputed):
            return False, f"Tampered entry_hash at audit id={row.id}"
        expected_prev = row.entry_hash
    return True, f"Verified {len(rows)} audit entries."
