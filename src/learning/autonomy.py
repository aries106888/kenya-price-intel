"""Unsupervised model autonomy layer: self-train, self-verify, self-heal, self-report.

Runs with no human input:
1. Weekly: runs the self-improvement cycle (champion/challenger gate).
2. Daily and after each cycle: verifies the signed manifest, every model file hash,
   and a live smoke forecast for each commodity using the latest feature row.
3. If a model file is corrupt/missing or predictions are invalid, restores the
   previous signed manifest automatically (self-heal).
4. Writes reports/autonomy_status.json and appends to the audit log.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.db.session import SessionLocal, init_db
from src.features.build_features import FEATURE_COLUMNS
from src.learning.retrain import rollback_model
from src.learning.self_improve import run_self_improvement_cycle
from src.models.artifacts import (
    ArtifactVerificationError,
    sha256_file,
    verify_and_load_booster,
    verify_manifest,
)
from src.security.audit import append_audit_log

FEATURES_PATH = Path("data/processed/features_weekly.parquet")
MANIFEST_PATH = Path("models/manifest.json")
BACKUP_MANIFEST_PATH = Path("models/previous_manifest.json")
AUTONOMY_REPORT_PATH = Path("reports/autonomy_status.json")
HORIZONS = tuple(range(1, 9))
logger = logging.getLogger(__name__)


def validate_forecast_output(
    pred: float,
    current: float,
    *,
    min_ratio: float = 0.25,
    max_ratio: float = 4.0,
) -> tuple[bool, str]:
    """Check one model output is finite, positive, and plausible vs the current price."""
    if not math.isfinite(pred):
        return False, "non_finite_prediction"
    if pred <= 0:
        return False, "non_positive_prediction"
    if current > 0:
        if pred < current * min_ratio:
            return False, f"below_plausible_band({pred:.2f} < {current * min_ratio:.2f})"
        if pred > current * max_ratio:
            return False, f"above_plausible_band({pred:.2f} > {current * max_ratio:.2f})"
    return True, "ok"


def _hash_check_artifacts(manifest: dict[str, Any]) -> list[str]:
    """Return artifact keys whose files are missing or fail SHA-256 verification."""
    bad: list[str] = []
    for key, info in (manifest.get("artifacts") or {}).items():
        path = Path(info.get("path", ""))
        if not path.is_file():
            bad.append(f"{key}:missing")
            continue
        if sha256_file(path) != str(info.get("sha256")):
            bad.append(f"{key}:hash_mismatch")
    return bad


def _smoke_predictions(
    df: pd.DataFrame,
    manifest_path: Path,
    *,
    signing_key: str | None = None,
) -> tuple[int, int, list[str]]:
    """Run a live prediction for every commodity/horizon head and validate the output."""
    checked = 0
    failed = 0
    issues: list[str] = []
    if df.empty:
        return 0, 0, ["features_empty"]
    feat_cols = [c for c in FEATURE_COLUMNS if c in df.columns]
    for comm in sorted(df["commodity"].dropna().unique().tolist()):
        sub = df[df["commodity"] == comm].sort_values("week_start")
        if sub.empty:
            continue
        latest = sub.iloc[[-1]]
        current = float(latest["price_kes_kg"].iloc[0])
        X = latest[feat_cols]
        for h in HORIZONS:
            key = f"{comm}_h{h}_p50"
            checked += 1
            try:
                booster = verify_and_load_booster(key, manifest_path=manifest_path)
                pred = float(booster.predict(X)[0])
            except Exception as exc:  # noqa: BLE001
                failed += 1
                issues.append(f"{key}:load_error:{type(exc).__name__}")
                continue
            ok, reason = validate_forecast_output(pred, current)
            if not ok:
                failed += 1
                issues.append(f"{key}:{reason}")
    return checked, failed, issues


def run_model_health_check(
    *,
    features_path: Path = FEATURES_PATH,
    manifest_path: Path = MANIFEST_PATH,
    backup_manifest_path: Path = BACKUP_MANIFEST_PATH,
    report_path: Path = AUTONOMY_REPORT_PATH,
    signing_key: str | None = None,
    write_audit: bool = True,
) -> dict[str, Any]:
    """Verify models independently and auto-rollback if anything is broken."""
    report: dict[str, Any] = {
        "checked_at": datetime.now(UTC).isoformat(),
        "status": "ok",
        "healed": False,
        "manifest_version": None,
        "artifacts_checked": 0,
        "bad_artifacts": [],
        "predictions_checked": 0,
        "predictions_failed": 0,
        "issues": [],
    }

    def _evaluate(mpath: Path) -> tuple[dict[str, Any] | None, list[str], int, int, list[str]]:
        try:
            manifest = verify_manifest(mpath, signing_key=signing_key)
        except Exception as exc:  # noqa: BLE001
            return None, [f"manifest:{type(exc).__name__}:{exc}"], 0, 0, []
        bad = _hash_check_artifacts(manifest)
        df = pd.read_parquet(features_path) if features_path.is_file() else pd.DataFrame()
        checked, failed, issues = _smoke_predictions(df, mpath, signing_key=signing_key)
        return manifest, bad, checked, failed, issues

    manifest, bad, checked, failed, issues = _evaluate(manifest_path)
    if manifest is not None:
        report["manifest_version"] = manifest.get("version")
        report["artifacts_checked"] = len(manifest.get("artifacts") or {})
    report["bad_artifacts"] = bad
    report["predictions_checked"] = checked
    report["predictions_failed"] = failed
    report["issues"] = issues + bad

    if manifest is None or bad or failed:
        report["status"] = "degraded"
        # Self-heal: restore the previous signed manifest when one exists
        if backup_manifest_path.is_file():
            try:
                rolled = rollback_model(
                    manifest_path=manifest_path,
                    backup_path=backup_manifest_path,
                    signing_key=signing_key,
                )
                manifest2, bad2, checked2, failed2, issues2 = _evaluate(manifest_path)
                if manifest2 is not None and not bad2 and not failed2:
                    report.update(
                        {
                            "status": "ok",
                            "healed": True,
                            "healed_from": manifest.get("version") if manifest else None,
                            "manifest_version": manifest2.get("version"),
                            "artifacts_checked": len(manifest2.get("artifacts") or {}),
                            "bad_artifacts": [],
                            "predictions_checked": checked2,
                            "predictions_failed": 0,
                            "issues": [],
                            "rollback": rolled,
                        }
                    )
                else:
                    report["issues"] = report["issues"] + ["rollback_incomplete"] + issues2 + bad2
            except Exception as exc:  # noqa: BLE001
                report["issues"].append(f"rollback_failed:{type(exc).__name__}")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if write_audit:
        try:
            init_db()
            with SessionLocal() as db:
                append_audit_log(
                    db,
                    actor="autonomy_monitor",
                    action="model_health_check",
                    target=str(report["manifest_version"]),
                    reason=(
                        f"status={report['status']}, healed={report['healed']}, "
                        f"predictions_failed={report['predictions_failed']}, "
                        f"bad_artifacts={len(report['bad_artifacts'])}"
                    ),
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("audit log write failed: %s", type(exc).__name__)
    return report


def run_unsupervised_cycle(
    *,
    run_self_improve: bool = True,
    signing_key: str | None = None,
) -> dict[str, Any]:
    """One fully unattended cycle: self-improve (optional), then verify and heal."""
    result: dict[str, Any] = {"started_at": datetime.now(UTC).isoformat()}
    if run_self_improve:
        try:
            telemetry = run_self_improvement_cycle(signing_key=signing_key)
            result["self_improve"] = {
                "previous_version": telemetry.get("previous_version"),
                "active_version": telemetry.get("active_version"),
                "promoted_count": telemetry.get("promoted_count"),
                "hold_count": telemetry.get("hold_count"),
            }
        except (ArtifactVerificationError, ValueError) as exc:
            result["self_improve_error"] = f"{type(exc).__name__}: {exc}"
    result["health"] = run_model_health_check(signing_key=signing_key)
    result["finished_at"] = datetime.now(UTC).isoformat()
    return result


if __name__ == "__main__":
    out = run_unsupervised_cycle()
    print(json.dumps(out, indent=2))
