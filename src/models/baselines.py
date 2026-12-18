"""Baseline forecasting models and regression metrics."""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute MAE, RMSE, and MAPE (ignoring zero actuals in MAPE)."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    mask = np.isfinite(yt) & np.isfinite(yp)
    yt, yp = yt[mask], yp[mask]
    if len(yt) == 0:
        return {"mae": float("nan"), "rmse": float("nan"), "mape": float("nan")}
    err = yt - yp
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    nonzero = yt != 0
    mape = float(np.mean(np.abs(err[nonzero] / yt[nonzero])) * 100.0) if np.any(nonzero) else 0.0
    return {"mae": round(mae, 3), "rmse": round(rmse, 3), "mape": round(mape, 2)}


def last_value_baseline(df: pd.DataFrame) -> np.ndarray:
    """Predict y(t+h) = y(t) (current price at forecast origin)."""
    return np.asarray(df["price_kes_kg"].to_numpy(dtype=np.float64), dtype=np.float64)


def seasonal_naive_baseline(df: pd.DataFrame, horizon: int) -> np.ndarray:
    """Predict y(t+h) = y(t+h-52) if available, falling back to lag_52 or last value."""
    # Since df is sorted by (commodity, market, week_start), shift(52 - horizon) within group
    # gives the price 52 weeks before target week (t+h).
    shifted = df.groupby(["commodity", "market"])["price_kes_kg"].shift(52 - horizon)
    fallback = (
        df["lag_52"].fillna(df["price_kes_kg"]) if "lag_52" in df.columns else df["price_kes_kg"]
    )
    return np.asarray(shifted.fillna(fallback).to_numpy(dtype=np.float64), dtype=np.float64)
