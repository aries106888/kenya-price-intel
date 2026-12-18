"""Evidence-based anomaly explanation generator (never claims certainty)."""

from __future__ import annotations

import pandas as pd


def explain_anomaly(
    row: pd.Series,
    *,
    national_median: float | None = None,
    county_rain_median: float | None = None,
    neighbor_pct_change: float | None = None,
    seasonal_median: float | None = None,
) -> str:
    """Generate a plain-language, evidence-only explanation for a detected anomaly."""
    factors: list[str] = []

    rain_4w = row.get("rain_sum_4w")
    if (
        rain_4w is not None
        and pd.notna(rain_4w)
        and county_rain_median is not None
        and county_rain_median > 0
        and float(rain_4w) < 0.5 * county_rain_median
    ):
        factors.append(
            f"4-week rainfall ({float(rain_4w):.1f} mm) is below county norm "
            f"({county_rain_median:.1f} mm)"
        )

    if neighbor_pct_change is not None and abs(neighbor_pct_change) >= 0.12:
        direction = "rose" if neighbor_pct_change > 0 else "fell"
        factors.append(
            f"nearby markets in the same county also {direction} "
            f"({neighbor_pct_change * 100:+.1f}%)"
        )

    price = float(row.get("price_kes_kg", 0.0))
    if seasonal_median is not None and seasonal_median > 0:
        seas_diff = (price - seasonal_median) / seasonal_median
        if abs(seas_diff) >= 0.20:
            factors.append(
                f"price is {seas_diff * 100:+.1f}% vs seasonal norm ({seasonal_median:.1f} KES/kg)"
            )

    if national_median is not None and national_median > 0:
        nat_diff = (price - national_median) / national_median
        if abs(nat_diff) >= 0.30:
            factors.append(
                f"price diverges {nat_diff * 100:+.1f}% from national median "
                f"({national_median:.1f} KES/kg)"
            )

    if not factors:
        return "Unexplained by available weather/market indicators, needs human review."

    return "Likely contributing factors: " + "; ".join(factors) + "."
