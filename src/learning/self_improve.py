"""Autonomous, safe self-improving ML loop matching the ShambaLens ML architecture.

Flow:
1. Load verified weekly features (KAMIS prices + NASA POWER weather).
2. Measure data drift (PSI & KS) comparing recent weeks against historical baseline.
3. Evaluate current Champion models (native LightGBM) on a held-out recent time window.
4. Train multiple diverse Challenger candidates (recency-weighted, regularized, tuned depth)
   and compute normalized feature contribution rasters (gain importance per feature).
5. Enforce strict promotion gate: a Challenger replaces the Champion for a commodity/horizon
   ONLY if it strictly beats BOTH the current Champion MAE AND the seasonal-naive baseline MAE.
6. Back up previous manifest, sign the updated manifest with HMAC-SHA256, and record every
   promotion/hold decision in the hash-chained audit log and reports/ml_telemetry.json.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from src.db.session import SessionLocal, init_db
from src.features.build_features import FEATURE_COLUMNS
from src.learning.drift import detect_drift
from src.learning.retrain import backup_manifest_before_promotion, decide_promotion
from src.models.artifacts import (
    sha256_file,
    verify_and_load_booster,
    verify_manifest,
    write_signed_manifest,
)
from src.models.baselines import compute_metrics, seasonal_naive_baseline
from src.security.audit import append_audit_log

HORIZONS = tuple(range(1, 9))

# Diverse challenger search space so the loop can explore and genuinely improve over time
CHALLENGER_CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "name": "reg_l1l2",
        "n_estimators": 260,
        "learning_rate": 0.04,
        "num_leaves": 23,
        "min_child_samples": 30,
        "reg_alpha": 0.5,
        "reg_lambda": 2.0,
        "subsample": 0.85,
        "colsample_bytree": 0.8,
        "recency_decay": 0.0,
    },
    {
        "name": "recency_weighted",
        "n_estimators": 240,
        "learning_rate": 0.045,
        "num_leaves": 31,
        "min_child_samples": 20,
        "reg_alpha": 0.2,
        "reg_lambda": 1.0,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "recency_decay": 0.015,
    },
    {
        "name": "shallow_robust",
        "n_estimators": 300,
        "learning_rate": 0.03,
        "num_leaves": 15,
        "min_child_samples": 40,
        "reg_alpha": 1.0,
        "reg_lambda": 3.0,
        "subsample": 0.8,
        "colsample_bytree": 0.75,
        "recency_decay": 0.008,
    },
)


def _compute_sample_weights(df: pd.DataFrame, decay: float) -> np.ndarray | None:
    """Compute exponential recency weights so recent market weeks carry more signal."""
    if decay <= 0.0 or df.empty:
        return None
    week_dt = pd.to_datetime(df["week_start"])
    max_dt = week_dt.max()
    weeks_ago = ((max_dt - week_dt).dt.days / 7.0).clip(lower=0.0).to_numpy(dtype=np.float64)
    return np.asarray(np.exp(-decay * weeks_ago), dtype=np.float64)


def _fit_candidate(
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    cfg: dict[str, Any],
    *,
    sample_weight: np.ndarray | None = None,
    objective: str = "regression",
    alpha: float | None = None,
) -> lgb.LGBMRegressor:
    params: dict[str, Any] = {
        "objective": objective,
        "n_estimators": int(cfg["n_estimators"]),
        "learning_rate": float(cfg["learning_rate"]),
        "num_leaves": int(cfg["num_leaves"]),
        "min_child_samples": int(cfg["min_child_samples"]),
        "reg_alpha": float(cfg["reg_alpha"]),
        "reg_lambda": float(cfg["reg_lambda"]),
        "subsample": float(cfg["subsample"]),
        "colsample_bytree": float(cfg["colsample_bytree"]),
        "random_state": 42,
        "n_jobs": 2,
        "verbose": -1,
    }
    if alpha is not None:
        params["alpha"] = alpha
    model = lgb.LGBMRegressor(**params)
    model.fit(X_train, y_train, sample_weight=sample_weight)
    return model


def _normalized_feature_contributions(booster: lgb.Booster) -> list[dict[str, float | str]]:
    """Return normalized gain-based feature contributions (proxy for SHAP raster)."""
    names = booster.feature_name()
    gains = np.asarray(booster.feature_importance(importance_type="gain"), dtype=np.float64)
    total = float(np.sum(gains))
    if total <= 0:
        return [{"feature": n, "weight": 0.0} for n in names]
    pairs = sorted(
        zip(names, gains / total, strict=False),
        key=lambda x: x[1],
        reverse=True,
    )
    return [{"feature": str(n), "weight": round(float(w), 4)} for n, w in pairs]


def run_self_improvement_cycle(
    features_path: Path = Path("data/processed/features_weekly.parquet"),
    *,
    models_dir: Path = Path("models"),
    manifest_path: Path = Path("models/manifest.json"),
    backup_manifest_path: Path = Path("models/previous_manifest.json"),
    telemetry_path: Path = Path("reports/ml_telemetry.json"),
    candidates: tuple[dict[str, Any], ...] = CHALLENGER_CANDIDATES,
    eval_weeks: int = 12,
    signing_key: str | None = None,
    write_audit: bool = True,
) -> dict[str, Any]:
    """Run one safe self-learning cycle and return telemetry summary."""
    df = pd.read_parquet(features_path)
    df = df.sort_values(["commodity", "market", "week_start"]).reset_index(drop=True)
    feat_cols = [c for c in FEATURE_COLUMNS if c in df.columns]
    commodities = sorted(df["commodity"].dropna().unique().tolist())

    current_manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        current_manifest = verify_manifest(manifest_path, signing_key=signing_key)
    current_version = str(current_manifest.get("version", "v0"))
    existing_artifacts = dict(current_manifest.get("artifacts", {}))

    # Build next version label (v1 -> v2, v2 -> v3, etc.)
    if current_version.startswith("v") and current_version[1:].isdigit():
        next_version = f"v{int(current_version[1:]) + 1}"
    else:
        next_version = "v2"

    next_model_dir = models_dir / next_version
    next_model_dir.mkdir(parents=True, exist_ok=True)
    telemetry_path.parent.mkdir(parents=True, exist_ok=True)

    # Track updated artifacts (default to existing verified champion files)
    updated_artifact_paths: dict[str, Path] = {
        k: Path(v["path"]) for k, v in existing_artifacts.items()
    }

    promoted_count = 0
    hold_count = 0
    decisions: list[dict[str, Any]] = []
    commodity_summaries: dict[str, Any] = {}

    for comm in commodities:
        cdf = df[df["commodity"] == comm].copy().reset_index(drop=True)
        unique_weeks = sorted(cdf["week_start"].unique().tolist())
        if len(unique_weeks) < eval_weeks + 16:
            continue

        # Measure PSI & KS drift on price distribution (recent 12 weeks vs prior history)
        cutoff_week = unique_weeks[-eval_weeks]
        ref_prices = cdf.loc[cdf["week_start"] < cutoff_week, "price_kes_kg"].to_numpy(
            dtype=np.float64
        )
        cur_prices = cdf.loc[cdf["week_start"] >= cutoff_week, "price_kes_kg"].to_numpy(
            dtype=np.float64
        )
        drift_info = detect_drift(ref_prices, cur_prices)

        horizon_results: list[dict[str, Any]] = []
        h4_contributions: list[dict[str, float | str]] = []

        for h in HORIZONS:
            cdf[f"target_h{h}"] = cdf.groupby("market")["price_kes_kg"].shift(-h)
            valid = cdf[
                cdf[f"target_h{h}"].notna() & (~cdf["is_missing_beyond_2w"].astype(bool))
            ].copy()
            v_weeks = sorted(valid["week_start"].unique().tolist())
            if len(v_weeks) < eval_weeks + 12:
                continue

            split_week = v_weeks[-eval_weeks]
            tr = valid[valid["week_start"] < split_week]
            va = valid[valid["week_start"] >= split_week]
            if len(tr) < 50 or len(va) < 10:
                continue

            y_va = va[f"target_h{h}"].to_numpy(dtype=np.float64)
            seas_pred = seasonal_naive_baseline(va, h)
            seas_mae = compute_metrics(y_va, seas_pred)["mae"]

            # Evaluate current Champion on recent held-out window
            champ_key = f"{comm}_h{h}_p50"
            champ_mae = float("inf")
            champ_booster: lgb.Booster | None = None
            if champ_key in existing_artifacts:
                try:
                    champ_booster = verify_and_load_booster(
                        champ_key, manifest_path=manifest_path, signing_key=signing_key
                    )
                    champ_pred = np.asarray(champ_booster.predict(va[feat_cols]), dtype=np.float64)
                    champ_mae = compute_metrics(y_va, champ_pred)["mae"]
                except Exception:
                    champ_mae = float("inf")

            # Search diverse Challengers
            best_cfg: dict[str, Any] | None = None
            best_mae = float("inf")
            best_model: lgb.LGBMRegressor | None = None
            y_tr = tr[f"target_h{h}"].to_numpy(dtype=np.float64)

            for cfg in candidates:
                sw = _compute_sample_weights(tr, float(cfg.get("recency_decay", 0.0)))
                cand = _fit_candidate(tr[feat_cols], y_tr, cfg, sample_weight=sw)
                pred = np.asarray(cand.predict(va[feat_cols]), dtype=np.float64)
                mae = compute_metrics(y_va, pred)["mae"]
                if mae < best_mae:
                    best_mae = mae
                    best_cfg = cfg
                    best_model = cand

            promoted, reason = decide_promotion(
                challenger_mae=best_mae,
                champion_mae=champ_mae,
                seasonal_baseline_mae=seas_mae,
            )

            if promoted and best_cfg is not None and best_model is not None:
                promoted_count += 1
                # Refit final p50, q10, q90 on ALL valid data using winning challenger config
                sw_all = _compute_sample_weights(valid, float(best_cfg.get("recency_decay", 0.0)))
                X_all = valid[feat_cols]
                y_all = valid[f"target_h{h}"].to_numpy(dtype=np.float64)
                for tag, obj, alpha in (
                    ("p50", "regression", None),
                    ("q10", "quantile", 0.10),
                    ("q90", "quantile", 0.90),
                ):
                    final_reg = _fit_candidate(
                        X_all,
                        y_all,
                        best_cfg,
                        sample_weight=sw_all,
                        objective=obj,
                        alpha=alpha,
                    )
                    out_file = next_model_dir / f"{comm}_h{h}_{tag}.txt"
                    final_reg.booster_.save_model(str(out_file))
                    updated_artifact_paths[f"{comm}_h{h}_{tag}"] = out_file
                    if h == 4 and tag == "p50":
                        h4_contributions = _normalized_feature_contributions(final_reg.booster_)
                active_mae = best_mae
                gate_status = "promoted"
                winner = str(best_cfg["name"])
            else:
                hold_count += 1
                active_mae = champ_mae if np.isfinite(champ_mae) else best_mae
                gate_status = "challenger_hold"
                winner = "champion"
                if h == 4 and champ_booster is not None:
                    h4_contributions = _normalized_feature_contributions(champ_booster)

            rec = {
                "commodity": comm,
                "horizon_weeks": h,
                "eval_rows": int(len(va)),
                "champion_mae": round(champ_mae, 3) if np.isfinite(champ_mae) else None,
                "best_challenger": str(best_cfg["name"]) if best_cfg else None,
                "best_challenger_mae": round(best_mae, 3) if np.isfinite(best_mae) else None,
                "seasonal_mae": seas_mae,
                "active_mae": round(active_mae, 3),
                "gate_status": gate_status,
                "winner": winner,
                "reason": reason,
            }
            horizon_results.append(rec)
            decisions.append(rec)

        if horizon_results:
            avg_mae = float(np.mean([r["active_mae"] for r in horizon_results]))
            avg_seas = float(np.mean([r["seasonal_mae"] for r in horizon_results]))
            promoted_here = sum(1 for r in horizon_results if r["gate_status"] == "promoted")
            commodity_summaries[comm] = {
                "avg_model_mae": round(avg_mae, 3),
                "avg_seasonal_mae": round(avg_seas, 3),
                "beats_seasonal": bool(avg_mae < avg_seas),
                "psi_drift": drift_info["psi"],
                "drift_detected": drift_info["drift_detected"],
                "drift_reason": drift_info["reason"],
                "gate_status": "Champion Updated" if promoted_here > 0 else "Champion Held",
                "promoted_horizons": promoted_here,
                "horizons": horizon_results,
                "top_features_h4": h4_contributions[:10],
            }

    # Only bump & re-sign manifest if at least one horizon improved and was promoted
    manifest_version = current_version
    if promoted_count > 0:
        if manifest_path.is_file():
            backup_manifest_before_promotion(
                manifest_path=manifest_path,
                backup_path=backup_manifest_path,
                signing_key=signing_key,
            )
        snap_hash = sha256_file(features_path)
        write_signed_manifest(
            version=next_version,
            artifacts=updated_artifact_paths,
            metrics={
                "rows": current_manifest.get("metrics", {}).get("rows", []),
                "self_improve_decisions": decisions,
                "promoted_count": promoted_count,
                "hold_count": hold_count,
            },
            data_snapshot_sha256=snap_hash,
            manifest_path=manifest_path,
            signing_key=signing_key,
        )
        manifest_version = next_version

    telemetry: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "previous_version": current_version,
        "active_version": manifest_version,
        "eval_window_weeks": eval_weeks,
        "promoted_count": promoted_count,
        "hold_count": hold_count,
        "data_snapshot_sha256": sha256_file(features_path)[:16],
        "commodities": commodity_summaries,
    }
    telemetry_path.write_text(json.dumps(telemetry, indent=2), encoding="utf-8")

    if write_audit:
        init_db()
        with SessionLocal() as db:
            append_audit_log(
                db,
                actor="self_improve_loop",
                action="champion_challenger_cycle",
                target=f"{current_version}->{manifest_version}",
                reason=(
                    f"Promoted {promoted_count} horizon heads, held {hold_count}. "
                    f"Eval window={eval_weeks}w."
                ),
            )

    return telemetry


if __name__ == "__main__":
    summary = run_self_improvement_cycle()
    print(
        f"Self-improvement complete: {summary['previous_version']} -> {summary['active_version']} "
        f"(promoted={summary['promoted_count']}, held={summary['hold_count']})"
    )
