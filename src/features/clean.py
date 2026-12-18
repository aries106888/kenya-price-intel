"""Phase 2 cleaning: KES/kg normalization, outlier quarantine, and weekly aggregation."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml


def load_commodity_config(
    config_path: Path = Path("config/commodities.yaml"),
) -> dict[str, dict[str, Any]]:
    """Load commodity normalization and plausibility rules from YAML."""
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return dict(data.get("commodities", {}))


def _unit_divisor_kg(unit_str: object, default_bag_kg: float) -> float:
    s = str(unit_str or "kg").lower().strip()
    if "kg" in s:
        m = re.search(r"(\d+(?:\.\d+)?)\s*kg", s)
        if m:
            val = float(m.group(1))
            return val if val > 0 else 1.0
        return 1.0
    if "bag" in s or "sack" in s:
        return default_bag_kg
    return 1.0


def clean_and_aggregate_weekly(
    kamis_df: pd.DataFrame,
    *,
    commodities_cfg: dict[str, dict[str, Any]] | None = None,
    quarantine_path: Path | None = Path("data/processed/quarantined_prices.csv"),
    output_path: Path | None = Path("data/processed/weekly_prices.csv"),
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Normalize to KES/kg, quarantine outliers, aggregate weekly, and forward-fill <= 2 weeks."""
    cfg = commodities_cfg or load_commodity_config()
    if kamis_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    df = kamis_df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df[df["date"].notna()].copy()

    # Normalize units to KES/kg
    def _to_kes_kg(row: pd.Series, col: str) -> float:
        val = pd.to_numeric(row.get(col), errors="coerce")
        if pd.isna(val):
            return float("nan")
        comm = str(row.get("commodity", "")).lower()
        bag_kg = float(cfg.get(comm, {}).get("default_bag_kg", 90.0))
        div = _unit_divisor_kg(row.get("unit", "KES/kg"), bag_kg)
        return float(val) / div

    df["retail_kes_kg"] = df.apply(lambda r: _to_kes_kg(r, "retail_price"), axis=1)
    df["wholesale_kes_kg"] = df.apply(lambda r: _to_kes_kg(r, "wholesale_price"), axis=1)
    df["price_kes_kg"] = df["retail_kes_kg"].fillna(df["wholesale_kes_kg"])

    # Documented outlier rule 1: non-positive or outside commodity plausible range
    reasons: list[str] = []
    for _, row in df.iterrows():
        p = row["price_kes_kg"]
        comm = str(row.get("commodity", "")).lower()
        bounds = cfg.get(comm, {}).get("plausible_kes_per_kg", {"min": 5.0, "max": 1000.0})
        if pd.isna(p):
            reasons.append("missing_price")
        elif p <= 0:
            reasons.append("non_positive_price")
        elif p < float(bounds["min"]) or p > float(bounds["max"]):
            reasons.append(f"out_of_plausible_range[{bounds['min']},{bounds['max']}]")
        else:
            reasons.append("")

    df["quarantine_reason"] = reasons

    # Documented outlier rule 2: > 4x or < 0.25x of commodity-level median (typo/unit error)
    valid_mask = df["quarantine_reason"] == ""
    comm_medians = df.loc[valid_mask].groupby("commodity")["price_kes_kg"].median().to_dict()
    for idx, row in df.loc[valid_mask].iterrows():
        med = comm_medians.get(row["commodity"])
        if med and (row["price_kes_kg"] > 4.0 * med or row["price_kes_kg"] < 0.25 * med):
            df.at[idx, "quarantine_reason"] = f"extreme_deviation_vs_median({med:.2f})"

    quarantined = df[df["quarantine_reason"] != ""].copy()
    clean = df[df["quarantine_reason"] == ""].copy()

    if quarantine_path is not None:
        quarantine_path.parent.mkdir(parents=True, exist_ok=True)
        quarantined.to_csv(quarantine_path, index=False)

    if clean.empty:
        return pd.DataFrame(), quarantined

    # Clean county & market names consistently
    clean["county"] = clean["county"].astype(str).str.strip().str.replace("-", " ", regex=False)
    clean["market"] = clean["market"].astype(str).str.strip()
    clean["week_start"] = clean["date"].dt.to_period("W-SUN").apply(lambda r: r.start_time)

    weekly = (
        clean.groupby(["commodity", "market", "county", "week_start"], as_index=False)
        .agg(
            price_kes_kg=("price_kes_kg", "median"),
            wholesale_kes_kg=("wholesale_kes_kg", "median"),
            retail_kes_kg=("retail_kes_kg", "median"),
            obs_count=("price_kes_kg", "count"),
        )
        .sort_values(["commodity", "market", "week_start"])
    )

    # Reindex weekly grid per (commodity, market, county), forward fill up to 2 weeks, flag rest
    filled_parts: list[pd.DataFrame] = []
    for (comm, mkt, county), grp in weekly.groupby(["commodity", "market", "county"]):
        grp = grp.sort_values("week_start").set_index("week_start")
        full_idx = pd.date_range(grp.index.min(), grp.index.max(), freq="7D", name="week_start")
        reindexed = grp.reindex(full_idx)
        was_missing = reindexed["price_kes_kg"].isna()
        reindexed["price_kes_kg"] = reindexed["price_kes_kg"].ffill(limit=2)
        reindexed["wholesale_kes_kg"] = reindexed["wholesale_kes_kg"].ffill(limit=2)
        reindexed["retail_kes_kg"] = reindexed["retail_kes_kg"].ffill(limit=2)
        reindexed["is_ffilled"] = was_missing & reindexed["price_kes_kg"].notna()
        reindexed["is_missing_beyond_2w"] = reindexed["price_kes_kg"].isna()
        reindexed["obs_count"] = reindexed["obs_count"].fillna(0).astype(int)
        reindexed["commodity"] = comm
        reindexed["market"] = mkt
        reindexed["county"] = county
        filled_parts.append(reindexed.reset_index())

    weekly_out = pd.concat(filled_parts, ignore_index=True)
    weekly_out["week_start"] = pd.to_datetime(weekly_out["week_start"]).dt.strftime("%Y-%m-%d")
    # Ensure standard numpy float64 dtypes
    for col in ("price_kes_kg", "wholesale_kes_kg", "retail_kes_kg"):
        weekly_out[col] = pd.to_numeric(weekly_out[col], errors="coerce").astype(np.float64)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        weekly_out.to_csv(output_path, index=False)

    return weekly_out, quarantined
