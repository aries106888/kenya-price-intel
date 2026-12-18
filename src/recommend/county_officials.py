"""County officials weekly summary export (CSV and plain-text/PDF-ready report)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def export_county_weekly_summary(
    features_df: pd.DataFrame,
    *,
    county: str,
    output_dir: Path = Path("reports"),
) -> dict[str, Path]:
    """Export weekly summary CSV and markdown/text brief for a county official."""
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = county.strip().lower().replace(" ", "_")
    sub = features_df[features_df["county"].str.lower() == county.strip().lower()].copy()

    csv_path = output_dir / f"county_summary_{slug}.csv"
    txt_path = output_dir / f"county_summary_{slug}.txt"

    if sub.empty:
        pd.DataFrame(columns=["commodity", "market", "week_start", "price_kes_kg"]).to_csv(
            csv_path, index=False
        )
        txt_path.write_text(f"No data available for county: {county}\n", encoding="utf-8")
        return {"csv": csv_path, "report": txt_path}

    latest_week = sub["week_start"].max()
    latest = (
        sub.sort_values("week_start")
        .groupby(["commodity", "market"], as_index=False)
        .last()
        .sort_values(["commodity", "price_kes_kg"], ascending=[True, False])
    )
    latest[["commodity", "market", "week_start", "price_kes_kg", "pct_change_4w"]].to_csv(
        csv_path, index=False
    )

    lines = [
        f"COUNTY FOOD PRICE WEEKLY BRIEF - {county.upper()}",
        f"Latest week: {latest_week}",
        "",
    ]
    for comm, grp in latest.groupby("commodity"):
        lines.append(
            f"- {str(comm).title()}: median {grp['price_kes_kg'].median():.1f} KES/kg "
            f"(range {grp['price_kes_kg'].min():.1f} - {grp['price_kes_kg'].max():.1f} KES/kg, "
            f"{len(grp)} markets)"
        )
    lines.append("\nNote: Statistical summary only; not a price guarantee.")
    txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"csv": csv_path, "report": txt_path}
