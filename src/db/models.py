"""SQLAlchemy 2.0 ORM models for Kenya Food Price Intelligence Platform."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class PriceRecord(Base):
    __tablename__ = "price_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[str] = mapped_column(String(16), index=True)
    commodity: Mapped[str] = mapped_column(String(64), index=True)
    market: Mapped[str] = mapped_column(String(128), index=True)
    county: Mapped[str] = mapped_column(String(64), index=True)
    wholesale_kes_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    retail_kes_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_kes_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(32), index=True)
    fetched_at: Mapped[str] = mapped_column(String(64))
    raw_hash: Mapped[str] = mapped_column(String(64))
    validation_status: Mapped[str] = mapped_column(String(32), default="valid", index=True)
    quarantine_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class PipelineHealth(Base):
    __tablename__ = "pipeline_health"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    last_run_at: Mapped[str] = mapped_column(String(64))
    last_success_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32))  # ok, degraded, failed
    records_ingested: Mapped[int] = mapped_column(Integer, default=0)
    stale_days: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class AnomalyEvent(Base):
    __tablename__ = "anomaly_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    detected_at: Mapped[str] = mapped_column(String(64))
    week_start: Mapped[str] = mapped_column(String(16), index=True)
    commodity: Mapped[str] = mapped_column(String(64), index=True)
    market: Mapped[str] = mapped_column(String(128), index=True)
    county: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True)  # low, medium, high
    anomaly_type: Mapped[str] = mapped_column(String(32), index=True)
    score: Mapped[float] = mapped_column(Float)
    confidence: Mapped[float] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="open")


class ForecastRecord(Base):
    __tablename__ = "forecast_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String(64))
    commodity: Mapped[str] = mapped_column(String(64), index=True)
    market: Mapped[str] = mapped_column(String(128), index=True)
    county: Mapped[str] = mapped_column(String(64), index=True)
    origin_week: Mapped[str] = mapped_column(String(16), index=True)
    horizon_weeks: Mapped[int] = mapped_column(Integer)
    target_week: Mapped[str] = mapped_column(String(16), index=True)
    pred_p50: Mapped[float] = mapped_column(Float)
    pred_q10: Mapped[float] = mapped_column(Float)
    pred_q90: Mapped[float] = mapped_column(Float)
    model_version: Mapped[str] = mapped_column(String(32))
    actual_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    abs_error: Mapped[float | None] = mapped_column(Float, nullable=True)


class UnverifiedFeedback(Base):
    __tablename__ = "unverified_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String(64), index=True)
    reporter_hmac: Mapped[str] = mapped_column(String(64), index=True)
    commodity: Mapped[str] = mapped_column(String(64), index=True)
    market: Mapped[str] = mapped_column(String(128), index=True)
    county: Mapped[str] = mapped_column(String(64), index=True)
    reported_price: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32), default="unverified", index=True)
    quarantine_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Subscriber(Base):
    __tablename__ = "subscribers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone_hmac: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    phone_encrypted: Mapped[str] = mapped_column(Text)
    commodity: Mapped[str] = mapped_column(String(64), index=True)
    county: Mapped[str] = mapped_column(String(64), index=True)
    language: Mapped[str] = mapped_column(String(8), default="en")
    consent_at: Mapped[str] = mapped_column(String(64))
    consent_text: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class AlertQueue(Base):
    __tablename__ = "alert_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[str] = mapped_column(String(64))
    commodity: Mapped[str] = mapped_column(String(64), index=True)
    county: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16))
    message_en: Mapped[str] = mapped_column(Text)
    message_sw: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="pending_review", index=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(128))
    reason: Mapped[str] = mapped_column(Text)
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64), unique=True)


class ApiKeyRecord(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64))
    key_prefix: Mapped[str] = mapped_column(String(16), index=True)
    key_hash: Mapped[str] = mapped_column(String(128), unique=True)
    role: Mapped[str] = mapped_column(String(32), default="subscriber")
    scopes: Mapped[str] = mapped_column(String(256), default="read")
    expires_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
