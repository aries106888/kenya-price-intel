"""Tests for the autonomous self-improving champion/challenger ML loop."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from src.learning.self_improve import run_self_improvement_cycle
from src.models.artifacts import verify_manifest


def test_self_improvement_cycle_promotes_and_writes_telemetry(tmp_path: Path) -> None:
    # Build labeled synthetic seasonal dataset for isolated unit testing
    rng = np.random.default_rng(7)
    weeks = pd.date_range("2024-01-01", periods=70, freq="7D")
    rows = []
    for mkt_idx, mkt in enumerate(("Wakulima", "Gikomba")):
        for i, wk in enumerate(weeks):
            price = 60.0 + 10.0 * np.sin(2.0 * np.pi * i / 52.0) + mkt_idx * 2.0 + rng.normal(0, 1)
            rows.append(
                {
                    "commodity": "maize",
                    "market": mkt,
                    "county": "Nairobi",
                    "week_start": wk.strftime("%Y-%m-%d"),
                    "price_kes_kg": price,
                    "is_missing_beyond_2w": False,
                    "lag_1": price - 0.5,
                    "lag_2": price - 1.0,
                    "lag_4": price - 1.5,
                    "lag_8": price - 2.0,
                    "lag_52": price,
                    "roll_mean_4": price,
                    "roll_std_4": 1.0,
                    "roll_mean_12": price,
                    "roll_std_12": 2.0,
                    "pct_change_1w": 0.01,
                    "pct_change_4w": 0.02,
                    "week_of_year": int(wk.isocalendar().week),
                    "month": int(wk.month),
                    "rain_sum_4w": 50.0,
                    "rain_sum_12w": 150.0,
                    "temp_mean_4w": 22.0,
                    "county_code": 0,
                    "market_code": mkt_idx,
                }
            )
    feat_path = tmp_path / "synthetic_features.parquet"
    pd.DataFrame(rows).to_parquet(feat_path, index=False)

    models_dir = tmp_path / "models"
    manifest_path = models_dir / "manifest.json"
    backup_path = models_dir / "previous_manifest.json"
    telemetry_path = tmp_path / "ml_telemetry.json"

    fast_cand = (
        {
            "name": "fast_reg",
            "n_estimators": 30,
            "learning_rate": 0.08,
            "num_leaves": 15,
            "min_child_samples": 10,
            "reg_alpha": 0.1,
            "reg_lambda": 1.0,
            "subsample": 0.9,
            "colsample_bytree": 0.9,
            "recency_decay": 0.01,
        },
    )

    res = run_self_improvement_cycle(
        feat_path,
        models_dir=models_dir,
        manifest_path=manifest_path,
        backup_manifest_path=backup_path,
        telemetry_path=telemetry_path,
        candidates=fast_cand,
        eval_weeks=8,
        signing_key="test-key",
        write_audit=False,
    )
    assert res["promoted_count"] >= 1
    assert telemetry_path.is_file()

    # Manifest must be valid & HMAC-verified
    manifest = verify_manifest(manifest_path, signing_key="test-key")
    assert manifest["version"] == res["active_version"]

    telemetry = json.loads(telemetry_path.read_text(encoding="utf-8"))
    assert "maize" in telemetry["commodities"]
    assert "psi_drift" in telemetry["commodities"]["maize"]
    assert len(telemetry["commodities"]["maize"]["top_features_h4"]) > 0
