"""Unit and artifact-integrity tests for Phase 3 modeling."""

from __future__ import annotations

import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
import pytest
from src.models.artifacts import (
    ArtifactVerificationError,
    verify_and_load_booster,
    write_signed_manifest,
)
from src.models.baselines import compute_metrics, last_value_baseline


def test_metrics_and_last_value_baseline() -> None:
    df = pd.DataFrame({"price_kes_kg": [50.0, 52.0, 54.0]})
    preds = last_value_baseline(df)
    assert np.allclose(preds, [50.0, 52.0, 54.0])
    m = compute_metrics(np.array([52.0, 54.0, 54.0]), preds)
    assert m["mae"] > 0


def test_tampered_artifact_and_manifest_rejected(tmp_path: Path) -> None:
    # Train a tiny synthetic booster (labeled synthetic test artifact)
    X = np.array([[1.0, 2.0], [2.0, 3.0], [3.0, 4.0], [4.0, 5.0]])
    y = np.array([10.0, 20.0, 30.0, 40.0])
    reg = lgb.LGBMRegressor(n_estimators=5, min_child_samples=1, verbose=-1)
    reg.fit(X, y)

    model_file = tmp_path / "synthetic_model.txt"
    reg.booster_.save_model(str(model_file))
    manifest_file = tmp_path / "manifest.json"

    write_signed_manifest(
        version="test-v1",
        artifacts={"maize_h1_p50": model_file},
        metrics={"mae": 1.0},
        data_snapshot_sha256="deadbeef",
        manifest_path=manifest_file,
        signing_key="test-secret-key",
    )

    # Valid load succeeds
    loaded = verify_and_load_booster(
        "maize_h1_p50", manifest_path=manifest_file, signing_key="test-secret-key"
    )
    assert loaded.num_trees() == 5

    # Wrong signing key rejected
    with pytest.raises(ArtifactVerificationError, match="signature"):
        verify_and_load_booster(
            "maize_h1_p50", manifest_path=manifest_file, signing_key="wrong-key"
        )

    # Tampered manifest rejected
    m_data = json.loads(manifest_file.read_text(encoding="utf-8"))
    m_data["version"] = "evil-v999"
    manifest_file.write_text(json.dumps(m_data), encoding="utf-8")
    with pytest.raises(ArtifactVerificationError, match="signature"):
        verify_and_load_booster(
            "maize_h1_p50", manifest_path=manifest_file, signing_key="test-secret-key"
        )

    # Re-sign, then tamper with the model file itself -> SHA-256 mismatch rejected
    write_signed_manifest(
        version="test-v1",
        artifacts={"maize_h1_p50": model_file},
        metrics={"mae": 1.0},
        data_snapshot_sha256="deadbeef",
        manifest_path=manifest_file,
        signing_key="test-secret-key",
    )
    model_file.write_text(
        model_file.read_text(encoding="utf-8") + "\n# tampered\n", encoding="utf-8"
    )
    with pytest.raises(ArtifactVerificationError, match="SHA-256"):
        verify_and_load_booster(
            "maize_h1_p50", manifest_path=manifest_file, signing_key="test-secret-key"
        )
