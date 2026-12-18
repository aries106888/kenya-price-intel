"""Opt-in subscriptions, consent logging, instant STOP, erasure, and alert review gate."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from src.db.models import AlertQueue, Subscriber
from src.messaging.adapters import MessagingAdapter
from src.security.crypto import decrypt_phone, encrypt_phone, mask_phone, phone_hmac

DEFAULT_CONSENT_TEXT = (
    "I opt in to receive Kenya food price updates and alerts. "
    "Data is used only for price alerts and deleted on STOP/erasure request (Kenya DPA 2019)."
)


def subscribe_phone(
    db: Session,
    *,
    phone: str,
    commodity: str,
    county: str,
    language: str = "en",
    consent_text: str = DEFAULT_CONSENT_TEXT,
) -> dict[str, object]:
    """Opt in a phone number with encrypted PII, keyed HMAC, and consent record."""
    h = phone_hmac(phone)
    existing = db.query(Subscriber).filter(Subscriber.phone_hmac == h).first()
    now_iso = datetime.now(UTC).isoformat()
    lang = "sw" if language.lower().startswith("sw") else "en"

    if existing is not None:
        existing.commodity = commodity.strip().lower()
        existing.county = county.strip()
        existing.language = lang
        existing.active = True
        existing.consent_at = now_iso
        existing.consent_text = consent_text
        db.commit()
        return {"status": "updated", "masked_phone": mask_phone(phone), "active": True}

    sub = Subscriber(
        phone_hmac=h,
        phone_encrypted=encrypt_phone(phone),
        commodity=commodity.strip().lower(),
        county=county.strip(),
        language=lang,
        consent_at=now_iso,
        consent_text=consent_text,
        active=True,
    )
    db.add(sub)
    db.commit()
    return {"status": "subscribed", "masked_phone": mask_phone(phone), "active": True}


def handle_stop(db: Session, phone: str) -> dict[str, object]:
    """Handle STOP/ACHA opt-out immediately."""
    h = phone_hmac(phone)
    sub = db.query(Subscriber).filter(Subscriber.phone_hmac == h).first()
    if sub is None:
        return {"status": "not_found", "active": False}
    sub.active = False
    db.commit()
    return {"status": "unsubscribed", "masked_phone": mask_phone(phone), "active": False}


def delete_subscriber_data(db: Session, phone: str) -> bool:
    """Erase subscriber record completely on data subject deletion request."""
    h = phone_hmac(phone)
    sub = db.query(Subscriber).filter(Subscriber.phone_hmac == h).first()
    if sub is None:
        return False
    db.delete(sub)
    db.commit()
    return True


def enqueue_alert(
    db: Session,
    *,
    commodity: str,
    county: str,
    severity: str,
    message_en: str,
    message_sw: str,
) -> AlertQueue:
    """Queue a high-severity alert for mandatory human admin review before broadcast."""
    item = AlertQueue(
        created_at=datetime.now(UTC).isoformat(),
        commodity=commodity.lower(),
        county=county,
        severity=severity,
        message_en=message_en,
        message_sw=message_sw,
        status="pending_review" if severity == "high" else "approved",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def approve_and_dispatch_alert(
    db: Session,
    *,
    alert_id: int,
    reviewer: str,
    adapter: MessagingAdapter,
) -> dict[str, object]:
    """Approve a queued alert and dispatch to matching active subscribers."""
    item = db.query(AlertQueue).filter(AlertQueue.id == alert_id).first()
    if item is None:
        raise ValueError("Alert not found")
    item.status = "approved"
    item.reviewed_by = reviewer
    item.reviewed_at = datetime.now(UTC).isoformat()
    db.commit()

    subs = (
        db.query(Subscriber)
        .filter(
            Subscriber.active.is_(True),
            Subscriber.commodity == item.commodity,
            Subscriber.county.ilike(item.county),
        )
        .all()
    )
    sent = 0
    for s in subs:
        phone = decrypt_phone(s.phone_encrypted)
        msg = item.message_sw if s.language == "sw" else item.message_en
        adapter.send_sms(phone, msg)
        sent += 1
    return {"alert_id": alert_id, "status": "dispatched", "recipients": sent}
