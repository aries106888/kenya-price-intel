"""Kenyan farmer, trader, buyer, and county early-warning recommendation engine."""

from __future__ import annotations

from typing import Any

import pandas as pd


def generate_market_advice(
    features_df: pd.DataFrame,
    *,
    commodity: str,
    county: str | None = None,
    transport_cost_kes_kg: float = 3.0,
) -> dict[str, Any]:
    """Produce seller best-market advice, buyer lowest-cost markets, and county early warnings."""
    comm = commodity.strip().lower()
    sub = features_df[features_df["commodity"].str.lower() == comm].copy()
    if sub.empty:
        return {
            "commodity": comm,
            "error": "No data available for commodity.",
            "disclaimer": "This is a forecast, not a guarantee.",
        }

    latest = sub.sort_values("week_start").groupby("market", as_index=False).last()
    if county:
        county_sub = latest[latest["county"].str.lower() == county.strip().lower()]
        pool = county_sub if not county_sub.empty else latest
    else:
        pool = latest

    pool = pool.copy()
    pool["net_sell_kes_kg"] = pool["price_kes_kg"] - transport_cost_kes_kg
    best_sell = pool.sort_values("net_sell_kes_kg", ascending=False).iloc[0]
    best_buy = pool.sort_values("price_kes_kg", ascending=True).iloc[0]

    med_price = float(pool["price_kes_kg"].median())
    pct_4w = float(best_sell.get("pct_change_4w") or 0.0)
    if pct_4w >= 0.08:
        action = "hold_if_possible"
        reason = f"Prices rose {pct_4w * 100:.1f}% over 4 weeks; upward momentum may continue."
    elif float(best_sell["net_sell_kes_kg"]) > med_price:
        action = "sell"
        reason = (
            f"{best_sell['market']} offers {float(best_sell['net_sell_kes_kg']):.1f} KES/kg net "
            f"(above median {med_price:.1f} KES/kg)."
        )
    else:
        action = "monitor"
        reason = "Prices are near regional median; monitor weekly updates."

    # County early warnings: counties with >= 15% 4-week surge
    county_chg = latest.groupby("county", as_index=False)["pct_change_4w"].median().dropna()
    warnings = [
        {
            "county": str(r["county"]),
            "pct_change_4w": round(float(r["pct_change_4w"]) * 100.0, 1),
            "warning": "Elevated 4-week price rise; monitor household food access.",
        }
        for _, r in county_chg[county_chg["pct_change_4w"] >= 0.15].iterrows()
    ]

    return {
        "commodity": comm,
        "county_filter": county,
        "seller_best_market": {
            "market": str(best_sell["market"]),
            "county": str(best_sell["county"]),
            "gross_kes_kg": round(float(best_sell["price_kes_kg"]), 2),
            "transport_cost_kes_kg": round(transport_cost_kes_kg, 2),
            "net_kes_kg": round(float(best_sell["net_sell_kes_kg"]), 2),
            "action": action,
            "evidence": reason,
            "confidence": "medium",
        },
        "buyer_lowest_market": {
            "market": str(best_buy["market"]),
            "county": str(best_buy["county"]),
            "price_kes_kg": round(float(best_buy["price_kes_kg"]), 2),
        },
        "county_early_warnings": warnings[:10],
        "disclaimer": "This is a forecast, not a guarantee.",
    }
