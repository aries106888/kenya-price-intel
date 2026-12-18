"""Tests for Phase 9 safe learning loop: drift, promotion, rollback, and poisoning resistance."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session
from src.db.session import create_db_engine, init_db
from src.learning.drift import detect_drift
from src.learning.feedback import aggregate_verified_feedback, submit_user_feedback
from src.learning.retrain import (
    backup_manifest_before_promotion,
    decide_promotion,
    rollback_model,
)
from src.learning.tracking import record_forecast, score_matured_forecasts
from src.models.artifacts import write_signed_manifest


def _make_session(tmp_path: Path) -> Session:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test_learn.db'}")
    init_db(engine)
    return Session(bind=engine)


def test_drift_detection() -> None:
    rng = np.random.default_rng(42)
    ref = rng.normal(60.0, 5.0, size=200)
    same = rng.normal(60.5, 5.0, size=200)
    shifted = rng.normal(95.0, 6.0, size=200)

    res_ok = detect_drift(ref, same, rolling_mae=5.0, baseline_mae=5.0)
    assert res_ok["drift_detected"] is False

    res_bad = detect_drift(ref, shifted, rolling_mae=8.0, baseline_mae=5.0)
    assert res_bad["drift_detected"] is True
    assert res_bad["data_drift"] is True
    assert res_bad["performance_drift"] is True


def test_promotion_and_rollback(tmp_path: Path) -> None:
    ok, _ = decide_promotion(challenger_mae=4.5, champion_mae=5.0, seasonal_baseline_mae=6.0)
    assert ok is True

    bad1, _ = decide_promotion(challenger_mae=6.5, champion_mae=7.0, seasonal_baseline_mae=6.0)
    assert bad1 is False

    bad2, _ = decide_promotion(challenger_mae=5.2, champion_mae=5.0, seasonal_baseline_mae=6.0)
    assert bad2 is False

    m_path = tmp_path / "manifest.json"
    b_path = tmp_path / "previous_manifest.json"
    write_signed_manifest(
        version="v1",
        artifacts={},
        metrics={"mae": 5.0},
        data_snapshot_sha256="aaa",
        manifest_path=m_path,
        signing_key="k",
    )
    backup_manifest_before_promotion(manifest_path=m_path, backup_path=b_path, signing_key="k")
    write_signed_manifest(
        version="v2",
        artifacts={},
        metrics={"mae": 4.5},
        data_snapshot_sha256="bbb",
        manifest_path=m_path,
        signing_key="k",
    )
    rb = rollback_model(manifest_path=m_path, backup_path=b_path, signing_key="k")
    assert rb["rolled_back_to"] == "v1"


def test_feedback_poisoning_resistance(tmp_path: Path) -> None:
    with _make_session(tmp_path) as db:
        # Attacker floods 50 fake high-price reports from 10 Sybil IDs
        for i in range(50):
            submit_user_feedback(
                db,
                reporter_id=f"+2547000000{i % 10:02d}",
                commodity="maize",
                market="Gikomba",
                county="Nairobi",
                reported_price=240.0,  # extreme vs official 62.0
            )

        agg = aggregate_verified_feedback(
            db,
            commodity="maize",
            market="Gikomba",
            official_reference_price=62.0,
        )
        assert agg["accepted"] is False
        assert agg["blended_price"] == 62.0


def test_forecast_tracking_and_scoring(tmp_path: Path) -> None:
    import pandas as pd

    with _make_session(tmp_path) as db:
        rec = record_forecast(
            db,
            commodity="maize",
            market="Wakulima",
            county="Nairobi",
            origin_week="2026-12-07",
            horizon_weeks=1,
            target_week="2026-12-14",
            pred_p50=60.0,
            pred_q10=55.0,
            pred_q90=65.0,
            model_version="v1",
        )
        actuals = pd.DataFrame(
            [
                {
                    "commodity": "maize",
                    "market": "Wakulima",
                    "week_start": "2026-12-14",
                    "price_kes_kg": 62.0,
                }
            ]
        )
        scored = score_matured_forecasts(db, actuals)
        assert scored == 1
        db.refresh(rec)
        assert rec.abs_error == 2.0
