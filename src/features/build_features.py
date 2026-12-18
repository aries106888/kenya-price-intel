"""Phase 2 feature engineering with strict causal (no-leakage) guarantees."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FEATURE_COLUMNS: list[str] = [
    "lag_1",
    "lag_2",
    "lag_4",
    "lag_8",
    "lag_52",
    "roll_mean_4",
    "roll_std_4",
    "roll_mean_12",
    "roll_std_12",
    "pct_change_1w",
    "pct_change_4w",
    "week_of_year",
    "month",
    "rain_sum_4w",
    "rain_sum_12w",
    "temp_mean_4w",
    "county_code",
    "market_code",
]


def _prepare_weekly_weather(weather_df: pd.DataFrame) -> pd.DataFrame:
    if weather_df.empty:
        return pd.DataFrame(columns=["county_norm", "week_start", "rainfall_mm", "temp_c"])
    w = weather_df.copy()
    w["date"] = pd.to_datetime(w["date"], errors="coerce")
    w = w[w["date"].notna()].copy()
    w["county_norm"] = w["county"].astype(str).str.lower().str.strip()
    w["week_start"] = w["date"].dt.to_period("W-SUN").apply(lambda r: r.start_time)
    agg = (
        w.groupby(["county_norm", "week_start"], as_index=False)
        .agg(
            rainfall_mm=("rainfall_mm", "sum"),
            temp_c=("temp_c", "mean"),
        )
        .sort_values(["county_norm", "week_start"])
    )
    agg["rain_sum_4w"] = agg.groupby("county_norm")["rainfall_mm"].transform(
        lambda s: s.rolling(4, min_periods=1).sum()
    )
    agg["rain_sum_12w"] = agg.groupby("county_norm")["rainfall_mm"].transform(
        lambda s: s.rolling(12, min_periods=1).sum()
    )
    agg["temp_mean_4w"] = agg.groupby("county_norm")["temp_c"].transform(
        lambda s: s.rolling(4, min_periods=1).mean()
    )
    return agg


def build_features(
    weekly_df: pd.DataFrame,
    weather_df: pd.DataFrame | None = None,
    *,
    output_path: Path | None = Path("data/processed/features_weekly.parquet"),
) -> pd.DataFrame:
    """Build strictly causal weekly features per (commodity, market) at forecast origin t."""
    if weekly_df.empty:
        return pd.DataFrame()

    df = weekly_df.copy()
    df["week_start_dt"] = pd.to_datetime(df["week_start"])
    df = df.sort_values(["commodity", "market", "week_start_dt"]).reset_index(drop=True)

    # All price lags and rolling stats use values <= t (available at forecast origin t)
    grp = df.groupby(["commodity", "market"])["price_kes_kg"]
    df["lag_1"] = grp.shift(1)
    df["lag_2"] = grp.shift(2)
    df["lag_4"] = grp.shift(4)
    df["lag_8"] = grp.shift(8)
    df["lag_52"] = grp.shift(52)

    df["roll_mean_4"] = grp.transform(lambda s: s.rolling(4, min_periods=1).mean())
    df["roll_std_4"] = grp.transform(lambda s: s.rolling(4, min_periods=2).std()).fillna(0.0)
    df["roll_mean_12"] = grp.transform(lambda s: s.rolling(12, min_periods=1).mean())
    df["roll_std_12"] = grp.transform(lambda s: s.rolling(12, min_periods=2).std()).fillna(0.0)

    df["pct_change_1w"] = (df["price_kes_kg"] - df["lag_1"]) / df["lag_1"].replace(0.0, np.nan)
    df["pct_change_4w"] = (df["price_kes_kg"] - df["lag_4"]) / df["lag_4"].replace(0.0, np.nan)

    iso_cal = df["week_start_dt"].dt.isocalendar()
    df["week_of_year"] = iso_cal.week.astype(int)
    df["month"] = df["week_start_dt"].dt.month.astype(int)

    # Stable deterministic categorical codes (sorted unique values)
    df["county_norm"] = df["county"].astype(str).str.lower().str.strip()
    df["county_code"] = pd.Categorical(df["county_norm"]).codes.astype(int)
    df["market_code"] = pd.Categorical(df["market"].astype(str).str.lower()).codes.astype(int)

    if weather_df is not None and not weather_df.empty:
        w_agg = _prepare_weekly_weather(weather_df)
        df = df.merge(
            w_agg[["county_norm", "week_start", "rain_sum_4w", "rain_sum_12w", "temp_mean_4w"]],
            left_on=["county_norm", "week_start_dt"],
            right_on=["county_norm", "week_start"],
            how="left",
            suffixes=("", "_w"),
        )
        if "week_start_w" in df.columns:
            df = df.drop(columns=["week_start_w"])
    else:
        df["rain_sum_4w"] = np.nan
        df["rain_sum_12w"] = np.nan
        df["temp_mean_4w"] = np.nan

    df["week_start"] = df["week_start_dt"].dt.strftime("%Y-%m-%d")
    df = df.drop(columns=["week_start_dt", "county_norm"])

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(output_path, index=False)

    return df
