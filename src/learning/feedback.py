"""User price feedback ingestion with anti-poisoning, anti-Sybil, and consensus defenses."""

from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta

import numpy as np
from sqlalchemy.orm import Session

from src.db.models import UnverifiedFeedback
from src.features.clean import load_commodity_config


def hash_reporter(reporter_id: str) -> str:
    """Keyed HMAC for pseudonymous reporter reputation and rate limiting."""
    key = os.environ.get("PHONE_HMAC_KEY", "dev-reporter-hmac-key").encode("utf-8")
    return hmac.new(key, reporter_id.strip().encode("utf-8"), hashlib.sha256).hexdigest()


def submit_user_feedback(
    db: Session,
    *,
    reporter_id: str,
    commodity: str,
    market: str,
    county: str,
    reported_price: float,
    max_per_reporter_per_day: int = 3,
    burst_cap_per_market_hour: int = 10,
) -> dict[str, object]:
    """Store user price report as UNVERIFIED and quarantine spam, bursts, or implausible prices."""
    now = datetime.now(UTC)
    now_iso = now.isoformat()
    rep_hmac = hash_reporter(reporter_id)
    comm = commodity.strip().lower()

    cfg = load_commodity_config()
    bounds = cfg.get(comm, {}).get("plausible_kes_per_kg", {"min": 10.0, "max": 500.0})

    status = "unverified"
    reason: str | None = None

    # 1. Plausible range check
    if reported_price < float(bounds["min"]) or reported_price > float(bounds["max"]):
        status = "quarantined"
        reason = f"implausible_price[{bounds['min']},{bounds['max']}]"

    # 2. Per-reporter daily rate limit
    if status == "unverified":
        day_cutoff = (now - timedelta(days=1)).isoformat()
        rep_count = (
            db.query(UnverifiedFeedback)
            .filter(
                UnverifiedFeedback.reporter_hmac == rep_hmac,
                UnverifiedFeedback.created_at >= day_cutoff,
            )
            .count()
        )
        if rep_count >= max_per_reporter_per_day:
            status = "quarantined"
            reason = "reporter_daily_rate_limit"

    # 3. Suspicious burst check per (commodity, market)
    if status == "unverified":
        hour_cutoff = (now - timedelta(hours=1)).isoformat()
        burst_count = (
            db.query(UnverifiedFeedback)
            .filter(
                UnverifiedFeedback.commodity == comm,
                UnverifiedFeedback.market == market.strip(),
                UnverifiedFeedback.created_at >= hour_cutoff,
            )
            .count()
        )
        if burst_count >= burst_cap_per_market_hour:
            status = "quarantined"
            reason = "suspicious_burst_quarantine"

    rec = UnverifiedFeedback(
        created_at=now_iso,
        reporter_hmac=rep_hmac,
        commodity=comm,
        market=market.strip(),
        county=county.strip(),
        reported_price=float(reported_price),
        status=status,
        quarantine_reason=reason,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return {"id": rec.id, "status": status, "quarantine_reason": reason}


def aggregate_verified_feedback(
    db: Session,
    *,
    commodity: str,
    market: str,
    official_reference_price: float,
    min_independent_reporters: int = 3,
    max_deviation_from_official: float = 0.25,
    max_feedback_blend_weight: float = 0.15,
) -> dict[str, object]:
    """Compute a poisoning-resistant consensus price only when independent reporters agree."""
    rows = (
        db.query(UnverifiedFeedback)
        .filter(
            UnverifiedFeedback.commodity == commodity.lower(),
            UnverifiedFeedback.market == market,
            UnverifiedFeedback.status == "unverified",
        )
        .all()
    )
    # Deduplicate by reporter_hmac (cap each reporter's influence to 1 vote)
    per_reporter: dict[str, float] = {}
    for r in rows:
        if r.reporter_hmac not in per_reporter:
            per_reporter[r.reporter_hmac] = float(r.reported_price)

    if len(per_reporter) < min_independent_reporters:
        return {
            "accepted": False,
            "reason": f"Need >= {min_independent_reporters} independent reporters "
            f"(got {len(per_reporter)}).",
            "blended_price": official_reference_price,
        }

    vals = np.array(list(per_reporter.values()), dtype=np.float64)
    med = float(np.median(vals))
    # Require agreement among reporters (MAD <= 15% of median) and sanity vs official price
    mad = float(np.median(np.abs(vals - med)))
    if med <= 0 or (mad / med) > 0.15:
        return {
            "accepted": False,
            "reason": "Reporters do not agree within 15% consensus band.",
            "blended_price": official_reference_price,
        }
    if official_reference_price > 0:
        if (
            abs(med - official_reference_price) / official_reference_price
            > max_deviation_from_official
        ):
            return {
                "accepted": False,
                "reason": "Consensus deviates too far from official reference price; quarantined.",
                "blended_price": official_reference_price,
            }

    # Bounded blend weight ensures even a coordinated flood cannot hijack the model
    blended = (1.0 - max_feedback_blend_weight) * official_reference_price + (
        max_feedback_blend_weight * med
    )
    return {
        "accepted": True,
        "independent_reporters": len(per_reporter),
        "consensus_median": round(med, 2),
        "blended_price": round(blended, 2),
    }
