"""Run verified LightGBM forecasts on real processed data and print a summary table."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from src.features.build_features import FEATURE_COLUMNS
from src.models.artifacts import verify_and_load_booster, verify_manifest


def main() -> int:
    features_path = Path("data/processed/features_weekly.parquet")
    manifest_path = Path("models/manifest.json")

    manifest = verify_manifest(manifest_path)
    df = pd.read_parquet(features_path)
    feat_cols = [c for c in FEATURE_COLUMNS if c in df.columns]

    print(
        f"Verified manifest: version={manifest.get('version')} "
        f"created_at={manifest.get('created_at')}"
    )
    print(f"Latest data week: {df['week_start'].max()}\n")

    header = (
        f"{'Commodity':<10} {'Market':<20} {'County':<14} {'Origin':<11} "
        f"{'H':<3} {'Now':>7} {'Forecast':>8} {'80% Interval':>16} {'Trend':<8}"
    )
    print(header)
    print("-" * len(header))

    for comm in ("maize", "beans", "potatoes"):
        sub_c = df[df["commodity"] == comm].sort_values("week_start")
        if sub_c.empty:
            continue
        # Pick the most actively reported market for this commodity
        top_market = str(sub_c["market"].value_counts().index[0])
        latest_row = sub_c[sub_c["market"] == top_market].iloc[[-1]]
        X = latest_row[feat_cols]
        now_p = float(latest_row["price_kes_kg"].iloc[0])
        county = str(latest_row["county"].iloc[0])
        origin = str(latest_row["week_start"].iloc[0])

        for h in (1, 4, 8):
            p50 = float(
                verify_and_load_booster(f"{comm}_h{h}_p50", manifest_path=manifest_path).predict(X)[
                    0
                ]
            )
            q10 = float(
                verify_and_load_booster(f"{comm}_h{h}_q10", manifest_path=manifest_path).predict(X)[
                    0
                ]
            )
            q90 = float(
                verify_and_load_booster(f"{comm}_h{h}_q90", manifest_path=manifest_path).predict(X)[
                    0
                ]
            )
            lo, hi = min(q10, p50, q90), max(q10, p50, q90)
            pct = ((p50 - now_p) / now_p * 100.0) if now_p > 0 else 0.0
            trend = "rising" if pct >= 3.0 else ("falling" if pct <= -3.0 else "stable")
            interval = f"{lo:.1f}-{hi:.1f}"
            print(
                f"{comm:<10} {top_market[:19]:<20} {county[:13]:<14} {origin:<11} "
                f"{h}w  {now_p:>7.2f} {p50:>8.2f} {interval:>16} {trend:<8}"
            )

    print("\nAll prices in KES/kg. Statistical forecasts only, not price guarantees.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
