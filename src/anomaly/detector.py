"""Three-level anomaly detection: data errors, price anomalies, and regional gaps."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sqlalchemy.orm import Session
from statsmodels.tsa.seasonal import STL

from src.anomaly.explainer import explain_anomaly
from src.db.models import AnomalyEvent


def detect_anomalies(
    features_df: pd.DataFrame,
    *,
    quarantined_df: pd.DataFrame | None = None,
    mad_threshold: float = 3.5,
    regional_gap_pct: float = 0.35,
) -> list[dict[str, Any]]:
    """Detect data, price (MAD/STL/IsolationForest), and regional anomalies."""
    now_iso = datetime.now(UTC).isoformat()
    events: list[dict[str, Any]] = []

    # Level 1: Data anomalies (quarantined rows)
    if quarantined_df is not None and not quarantined_df.empty:
        for _, r in quarantined_df.head(100).iterrows():
            events.append(
                {
                    "detected_at": now_iso,
                    "week_start": str(r.get("date", ""))[:10],
                    "commodity": str(r.get("commodity", "")),
                    "market": str(r.get("market", "")),
                    "county": str(r.get("county", "")),
                    "severity": "high",
                    "anomaly_type": "data_error",
                    "score": 10.0,
                    "confidence": 0.95,
                    "explanation": (
                        f"Quarantined data anomaly: {r.get('quarantine_reason', 'invalid_value')}."
                    ),
                    "status": "quarantined",
                }
            )

    if features_df.empty:
        return events

    df = features_df.copy()
    df["week_start"] = df["week_start"].astype(str)
    df = df.sort_values(["commodity", "market", "week_start"]).reset_index(drop=True)

    # Precompute national medians & county rain medians
    nat_med_map = df.groupby(["commodity", "week_start"])["price_kes_kg"].median().to_dict()
    rain_med_map = (
        df.groupby("county")["rain_sum_4w"].median().to_dict()
        if "rain_sum_4w" in df.columns
        else {}
    )
    df["week_of_year"] = pd.to_datetime(df["week_start"]).dt.isocalendar().week.astype(int)
    seas_med_map = df.groupby(["commodity", "week_of_year"])["price_kes_kg"].median().to_dict()

    # Level 2a: Rolling MAD + optional STL residual per (commodity, market)
    for (comm, mkt), grp in df.groupby(["commodity", "market"]):
        grp = grp.sort_values("week_start")
        prices = grp["price_kes_kg"].to_numpy(dtype=np.float64)
        if len(prices) < 8:
            continue

        # STL residual if >= 104 weeks (2 full annual cycles), else rolling median
        stl_resid = np.zeros_like(prices)
        if len(prices) >= 104 and np.nanstd(prices) > 0:
            try:
                res = STL(pd.Series(prices), period=52, robust=True).fit()
                stl_resid = np.asarray(res.resid, dtype=np.float64)
            except Exception:
                stl_resid = np.zeros_like(prices)

        for i in range(6, len(grp)):
            window = prices[max(0, i - 16) : i]
            med = float(np.median(window))
            mad = float(np.median(np.abs(window - med)))
            scale = max(1.4826 * mad, 0.05 * med, 1.0)
            z_mad = (prices[i] - med) / scale
            z_stl = abs(stl_resid[i]) / max(float(np.std(stl_resid)) or 1.0, 1.0)

            if abs(z_mad) >= mad_threshold or z_stl >= 4.0:
                row = grp.iloc[i]
                atype = "price_spike" if z_mad > 0 else "price_crash"
                sev = "high" if abs(z_mad) >= 5.0 else "medium"
                expl = explain_anomaly(
                    row,
                    national_median=nat_med_map.get((comm, row["week_start"])),
                    county_rain_median=rain_med_map.get(row["county"]),
                    seasonal_median=seas_med_map.get((comm, int(row["week_of_year"]))),
                )
                events.append(
                    {
                        "detected_at": now_iso,
                        "week_start": str(row["week_start"]),
                        "commodity": str(comm),
                        "market": str(mkt),
                        "county": str(row["county"]),
                        "severity": sev,
                        "anomaly_type": atype,
                        "score": round(float(abs(z_mad)), 2),
                        "confidence": round(min(0.95, 0.5 + 0.1 * abs(z_mad)), 2),
                        "explanation": expl,
                        "status": "open",
                    }
                )

    # Level 2b: Isolation Forest on latest week cross-section per commodity
    latest_week = df["week_start"].max()
    latest_df = df[df["week_start"] == latest_week].copy()
    if len(latest_df) >= 10:
        iso_cols = [c for c in ("price_kes_kg", "pct_change_1w", "pct_change_4w") if c in latest_df]
        X_iso = latest_df[iso_cols].fillna(0.0).to_numpy(dtype=np.float64)
        iso = IsolationForest(contamination=0.05, random_state=42)
        preds = iso.fit_predict(X_iso)
        scores = -iso.score_samples(X_iso)
        for idx, pred in enumerate(preds):
            if pred == -1:
                row = latest_df.iloc[idx]
                comm = str(row["commodity"])
                nat_med = nat_med_map.get((comm, str(row["week_start"])))
                expl = explain_anomaly(
                    row,
                    national_median=nat_med,
                    county_rain_median=rain_med_map.get(row["county"]),
                    seasonal_median=seas_med_map.get((comm, int(row["week_of_year"]))),
                )
                events.append(
                    {
                        "detected_at": now_iso,
                        "week_start": str(row["week_start"]),
                        "commodity": comm,
                        "market": str(row["market"]),
                        "county": str(row["county"]),
                        "severity": "medium",
                        "anomaly_type": "regional_gap"
                        if nat_med
                        and abs(float(row["price_kes_kg"]) - nat_med) / nat_med >= regional_gap_pct
                        else "price_spike",
                        "score": round(float(scores[idx]), 3),
                        "confidence": 0.72,
                        "explanation": expl,
                        "status": "open",
                    }
                )

    return events


def persist_anomalies(events: list[dict[str, Any]], db: Session) -> int:
    """Persist detected anomalies to DB, avoiding exact duplicates."""
    existing = {
        (r[0], r[1], r[2], r[3])
        for r in db.query(
            AnomalyEvent.week_start,
            AnomalyEvent.commodity,
            AnomalyEvent.market,
            AnomalyEvent.anomaly_type,
        ).all()
    }
    added = 0
    for ev in events:
        key = (ev["week_start"], ev["commodity"], ev["market"], ev["anomaly_type"])
        if key in existing:
            continue
        existing.add(key)
        db.add(AnomalyEvent(**ev))
        added += 1
    db.commit()
    return added
