"""Unit and leakage tests for Phase 2 cleaning and feature engineering."""

from __future__ import annotations

import pandas as pd
from src.features.build_features import FEATURE_COLUMNS, build_features
from src.features.clean import clean_and_aggregate_weekly


def test_clean_normalization_ffill_and_quarantine() -> None:
    raw = pd.DataFrame(
        [
            {
                "date": "2026-01-05",
                "commodity": "maize",
                "market": "Wakulima",
                "county": "Nairobi",
                "wholesale_price": 4500.0,
                "retail_price": None,
                "unit": "KES/90kg",
            },
            {
                "date": "2026-01-12",
                "commodity": "maize",
                "market": "Wakulima",
                "county": "Nairobi",
                "wholesale_price": 52.0,
                "retail_price": 60.0,
                "unit": "KES/kg",
            },
            # 3-week gap: Jan 19 & 26 ffilled, Feb 2 flagged missing
            {
                "date": "2026-02-09",
                "commodity": "maize",
                "market": "Wakulima",
                "county": "Nairobi",
                "wholesale_price": 54.0,
                "retail_price": 62.0,
                "unit": "KES/kg",
            },
            # Outlier -> quarantined, never deleted silently
            {
                "date": "2026-02-16",
                "commodity": "maize",
                "market": "Wakulima",
                "county": "Nairobi",
                "wholesale_price": 9999.0,
                "retail_price": 9999.0,
                "unit": "KES/kg",
            },
        ]
    )
    weekly, quarantined = clean_and_aggregate_weekly(raw, quarantine_path=None, output_path=None)
    assert len(quarantined) == 1
    assert "out_of_plausible_range" in quarantined.iloc[0]["quarantine_reason"]

    # 4500 / 90kg == 50.0 KES/kg
    assert weekly.iloc[0]["price_kes_kg"] == 50.0
    assert bool(weekly.iloc[1]["is_ffilled"]) is False
    # 2 weeks ffilled (2026-01-19, 2026-01-26)
    assert bool(weekly.iloc[2]["is_ffilled"]) is True
    assert bool(weekly.iloc[3]["is_ffilled"]) is True
    # 3rd missing week (2026-02-02) flagged as missing_beyond_2w
    assert bool(weekly.iloc[4]["is_missing_beyond_2w"]) is True


def test_no_future_leakage() -> None:
    dates = pd.date_range("2025-01-06", periods=60, freq="7D")
    base_df = pd.DataFrame(
        {
            "commodity": ["maize"] * 60,
            "market": ["Wakulima"] * 60,
            "county": ["Nairobi"] * 60,
            "week_start": dates.strftime("%Y-%m-%d"),
            "price_kes_kg": [50.0 + (i % 5) for i in range(60)],
        }
    )
    perturbed_df = base_df.copy()
    # Corrupt all prices after index 40
    perturbed_df.loc[41:, "price_kes_kg"] = 999.0

    feat_base = build_features(base_df, output_path=None)
    feat_pert = build_features(perturbed_df, output_path=None)

    cols = [c for c in FEATURE_COLUMNS if c in feat_base.columns]
    pd.testing.assert_frame_equal(
        feat_base.loc[:40, cols].reset_index(drop=True),
        feat_pert.loc[:40, cols].reset_index(drop=True),
    )
