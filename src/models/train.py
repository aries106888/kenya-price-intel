"""Phase 3 training: LightGBM multi-horizon (1-8w) quantile models with expanding-window CV."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from src.features.build_features import FEATURE_COLUMNS
from src.models.artifacts import sha256_file, write_signed_manifest
from src.models.baselines import compute_metrics, last_value_baseline, seasonal_naive_baseline

HORIZONS = tuple(range(1, 9))


def _fit_lgb(
    X_train: pd.DataFrame,
    y_train: np.ndarray,
    *,
    objective: str = "regression",
    alpha: float | None = None,
) -> lgb.LGBMRegressor:
    params: dict[str, Any] = {
        "objective": objective,
        "n_estimators": 200,
        "learning_rate": 0.05,
        "num_leaves": 31,
        "min_child_samples": 20,
        "subsample": 0.85,
        "colsample_bytree": 0.85,
        "random_state": 42,
        "n_jobs": 2,
        "verbose": -1,
    }
    if alpha is not None:
        params["alpha"] = alpha
    model = lgb.LGBMRegressor(**params)
    model.fit(X_train, y_train)
    return model


def train_and_evaluate(
    features_path: Path = Path("data/processed/features_weekly.parquet"),
    *,
    models_dir: Path = Path("models/v1"),
    manifest_path: Path = Path("models/manifest.json"),
    report_path: Path = Path("reports/model_metrics.md"),
    version: str = "v1",
    n_folds: int = 3,
    signing_key: str | None = None,
) -> dict[str, Any]:
    """Run expanding-window CV, train final models, sign manifest, and write metrics report."""
    df = pd.read_parquet(features_path)
    df = df.sort_values(["commodity", "market", "week_start"]).reset_index(drop=True)
    models_dir.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    feat_cols = [c for c in FEATURE_COLUMNS if c in df.columns]
    commodities = sorted(df["commodity"].dropna().unique().tolist())

    metrics_rows: list[dict[str, Any]] = []
    saved_artifacts: dict[str, Path] = {}

    for comm in commodities:
        cdf = df[df["commodity"] == comm].copy().reset_index(drop=True)
        unique_weeks = sorted(cdf["week_start"].unique().tolist())
        if len(unique_weeks) < 30:
            continue

        for h in HORIZONS:
            cdf[f"target_h{h}"] = cdf.groupby("market")["price_kes_kg"].shift(-h)
            valid = cdf[
                cdf[f"target_h{h}"].notna() & (~cdf["is_missing_beyond_2w"].astype(bool))
            ].copy()
            if len(valid) < 100:
                continue

            # Expanding-window time-based CV on unique_weeks
            val_weeks_all = sorted(valid["week_start"].unique().tolist())
            fold_size = max(4, len(val_weeks_all) // (n_folds + 2))
            preds_lgb: list[np.ndarray] = []
            preds_last: list[np.ndarray] = []
            preds_seas: list[np.ndarray] = []
            y_trues: list[np.ndarray] = []

            for fold in range(n_folds):
                split_idx = len(val_weeks_all) - (n_folds - fold) * fold_size
                end_idx = len(val_weeks_all) - (n_folds - fold - 1) * fold_size
                if split_idx <= 10 or end_idx <= split_idx:
                    continue
                train_cutoff = val_weeks_all[split_idx - 1]
                val_end = val_weeks_all[end_idx - 1]

                tr = valid[valid["week_start"] <= train_cutoff]
                va = valid[(valid["week_start"] > train_cutoff) & (valid["week_start"] <= val_end)]
                if len(tr) < 50 or len(va) < 10:
                    continue

                m_point = _fit_lgb(tr[feat_cols], tr[f"target_h{h}"].to_numpy(dtype=np.float64))
                preds_lgb.append(np.asarray(m_point.predict(va[feat_cols]), dtype=np.float64))
                preds_last.append(last_value_baseline(va))
                preds_seas.append(seasonal_naive_baseline(va, h))
                y_trues.append(va[f"target_h{h}"].to_numpy(dtype=np.float64))

            if not y_trues:
                continue

            yt_all = np.concatenate(y_trues)
            m_lgb = compute_metrics(yt_all, np.concatenate(preds_lgb))
            m_last = compute_metrics(yt_all, np.concatenate(preds_last))
            m_seas = compute_metrics(yt_all, np.concatenate(preds_seas))

            metrics_rows.append(
                {
                    "commodity": comm,
                    "horizon": h,
                    "n_eval": int(len(yt_all)),
                    "lgb_mae": m_lgb["mae"],
                    "lgb_rmse": m_lgb["rmse"],
                    "lgb_mape": m_lgb["mape"],
                    "last_mae": m_last["mae"],
                    "seas_mae": m_seas["mae"],
                    "beats_seasonal": bool(m_lgb["mae"] < m_seas["mae"]),
                }
            )

            # Fit final point + 10%/90% quantile models on all valid rows
            X_all = valid[feat_cols]
            y_all = valid[f"target_h{h}"].to_numpy(dtype=np.float64)
            for tag, obj, alpha in (
                ("p50", "regression", None),
                ("q10", "quantile", 0.10),
                ("q90", "quantile", 0.90),
            ):
                reg = _fit_lgb(X_all, y_all, objective=obj, alpha=alpha)
                out_file = models_dir / f"{comm}_h{h}_{tag}.txt"
                reg.booster_.save_model(str(out_file))
                saved_artifacts[f"{comm}_h{h}_{tag}"] = out_file

    metrics_df = pd.DataFrame(metrics_rows)
    lines = [
        "# Phase 3 Model Evaluation (Expanding-Window CV)",
        "",
        "| Commodity | Horizon | Eval Rows | LGB MAE | LGB RMSE | LGB MAPE (%) "
        "| Last-Val MAE | Seasonal-Naive MAE | Beats Seasonal |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for _, r in metrics_df.iterrows():
        lines.append(
            f"| {r['commodity']} | {r['horizon']}w | {r['n_eval']} | "
            f"{r['lgb_mae']} | {r['lgb_rmse']} | {r['lgb_mape']} | "
            f"{r['last_mae']} | {r['seas_mae']} | {r['beats_seasonal']} |"
        )
    report_text = "\n".join(lines) + "\n"
    report_path.write_text(report_text, encoding="utf-8")

    snap_hash = sha256_file(features_path)
    summary_metrics = {
        "rows": metrics_rows,
        "maize_beats_seasonal_count": int(
            metrics_df.loc[metrics_df["commodity"] == "maize", "beats_seasonal"].sum()
        )
        if not metrics_df.empty
        else 0,
    }
    write_signed_manifest(
        version=version,
        artifacts=saved_artifacts,
        metrics=summary_metrics,
        data_snapshot_sha256=snap_hash,
        manifest_path=manifest_path,
        signing_key=signing_key,
    )
    return summary_metrics
