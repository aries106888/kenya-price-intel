"""Forecast tracking and automatic scoring when actual prices arrive."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
from sqlalchemy.orm import Session

from src.db.models import ForecastRecord


def record_forecast(
    db: Session,
    *,
    commodity: str,
    market: str,
    county: str,
    origin_week: str,
    horizon_weeks: int,
    target_week: str,
    pred_p50: float,
    pred_q10: float,
    pred_q90: float,
    model_version: str,
) -> ForecastRecord:
    """Store a forecast for future accuracy scoring."""
    rec = ForecastRecord(
        created_at=datetime.now(UTC).isoformat(),
        commodity=commodity.lower(),
        market=market,
        county=county,
        origin_week=origin_week,
        horizon_weeks=horizon_weeks,
        target_week=target_week,
        pred_p50=pred_p50,
        pred_q10=pred_q10,
        pred_q90=pred_q90,
        model_version=model_version,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def score_matured_forecasts(db: Session, actuals_df: pd.DataFrame) -> int:
    """Score unscored forecasts whose target_week actuals have arrived."""
    if actuals_df.empty:
        return 0
    lookup = {
        (str(r["commodity"]).lower(), str(r["market"]), str(r["week_start"])): float(
            r["price_kes_kg"]
        )
        for _, r in actuals_df.iterrows()
        if pd.notna(r.get("price_kes_kg"))
    }
    unscored = db.query(ForecastRecord).filter(ForecastRecord.actual_price.is_(None)).all()
    scored = 0
    for rec in unscored:
        act = lookup.get((rec.commodity.lower(), rec.market, rec.target_week))
        if act is not None:
            rec.actual_price = act
            rec.abs_error = abs(act - rec.pred_p50)
            scored += 1
    db.commit()
    return scored
