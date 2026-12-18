"""Run Phase 1 real data collection and print a data quality report."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from src.scrapers.kamis import scrape_kamis
from src.scrapers.nasa_power import scrape_nasa_power
from src.scrapers.worldbank_rtfp import fetch_worldbank_wfp


def summarize_csv(name: str, path: Path) -> str:
    """Return a concise data quality summary for a CSV file."""
    if not path.exists():
        return f"## {name}\n- Status: MISSING ({path})\n"
    df = pd.read_csv(path, low_memory=False)
    lines = [f"## {name} ({path})"]
    lines.append(f"- Rows: {len(df)}")
    if "date" in df.columns and not df.empty:
        dates = pd.to_datetime(df["date"], errors="coerce").dropna()
        if not dates.empty:
            lines.append(f"- Date range: {dates.min().date()} to {dates.max().date()}")
    if "commodity" in df.columns:
        lines.append(f"- Commodities: {sorted(df['commodity'].dropna().unique().tolist())}")
    if "market" in df.columns:
        lines.append(f"- Unique markets: {df['market'].dropna().nunique()}")
    if "county" in df.columns:
        lines.append(f"- Unique counties: {df['county'].dropna().nunique()}")
    missing = df.isna().sum()
    missing_nonzero = {k: int(v) for k, v in missing.items() if v > 0}
    lines.append(f"- Missing values: {missing_nonzero if missing_nonzero else 'None'}")
    return "\n".join(lines) + "\n"


def main() -> int:
    """Collect real data from KAMIS, NASA POWER, and WFP/World Bank and print report."""
    print("Fetching KAMIS...")
    kamis_df = scrape_kamis()
    print(f"KAMIS rows: {len(kamis_df)}")

    print("Fetching NASA POWER...")
    weather_df = scrape_nasa_power()
    print(f"NASA POWER rows: {len(weather_df)}")

    print("Fetching WFP / World Bank Kenya food prices...")
    wb_df = fetch_worldbank_wfp()
    print(f"WFP/WB rows: {len(wb_df)}")

    report = "\n".join(
        [
            "# Phase 1 Data Quality Report",
            summarize_csv("KAMIS Live Market Prices", Path("data/raw/kamis/kamis_prices.csv")),
            summarize_csv(
                "NASA POWER Daily Weather", Path("data/raw/nasa_power/weather_daily.csv")
            ),
            summarize_csv(
                "WFP / World Bank Kenya Food Prices",
                Path("data/raw/worldbank/kenya_food_prices.csv"),
            ),
        ]
    )
    Path("reports/data_quality_report.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
