"""Tests for Phase 7 anomaly detection (labeled synthetic spike vs normal seasonality)."""

from __future__ import annotations

import numpy as np
import pandas as pd
from src.anomaly.detector import detect_anomalies


def test_synthetic_spike_detected_and_normal_seasonality_not_flagged() -> None:
    # Build 120 weeks of smooth seasonal maize prices (labeled synthetic test data)
    weeks = pd.date_range("2024-01-01", periods=120, freq="7D")
    t = np.arange(120, dtype=np.float64)
    seasonal = 60.0 + 8.0 * np.sin(2.0 * np.pi * t / 52.0)

    df_normal = pd.DataFrame(
        {
            "commodity": ["maize"] * 120,
            "market": ["Wakulima"] * 120,
            "county": ["Nairobi"] * 120,
            "week_start": weeks.strftime("%Y-%m-%d"),
            "price_kes_kg": seasonal,
            "pct_change_1w": 0.0,
            "pct_change_4w": 0.0,
        }
    )
    events_normal = detect_anomalies(df_normal)
    assert len(events_normal) == 0

    # Inject a synthetic spike at week 110
    df_spike = df_normal.copy()
    df_spike.loc[110, "price_kes_kg"] = 135.0
    events_spike = detect_anomalies(df_spike)
    spike_weeks = {e["week_start"] for e in events_spike if e["anomaly_type"] == "price_spike"}
    assert weeks[110].strftime("%Y-%m-%d") in spike_weeks
