"""English and Swahili SMS (<160 chars) and WhatsApp message formatters."""

from __future__ import annotations

import re

_UNSAFE_CLAIMS_RE = re.compile(
    r"\b(guarantee[ds]?|hakikisho|100%\s*sure|risk[- ]?free|certain\s+profit)\b",
    re.IGNORECASE,
)

COMMODITY_NAMES = {
    "maize": {"en": "Maize", "sw": "Mahindi"},
    "beans": {"en": "Beans", "sw": "Maharagwe"},
    "potatoes": {"en": "Potatoes", "sw": "Viazi"},
}


def _clean_field(val: str, max_len: int = 24) -> str:
    cleaned = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", val).split())
    return cleaned[:max_len]


def format_sms_forecast(
    *,
    commodity: str,
    market: str,
    current_kes_kg: float,
    forecast_kes_kg: float,
    horizon_weeks: int,
    language: str = "en",
) -> str:
    """Format a plain-language SMS under 160 characters in English or Swahili."""
    comm = COMMODITY_NAMES.get(
        commodity.lower(), {"en": commodity.title(), "sw": commodity.title()}
    )
    mkt = _clean_field(market, 18)
    lang = "sw" if language.lower().startswith("sw") else "en"

    if lang == "sw":
        msg = (
            f"{comm['sw']} {mkt}: Sasa KES {current_kes_kg:.0f}/kg. "
            f"Makadirio wiki {horizon_weeks}: KES {forecast_kes_kg:.0f}/kg. "
            f"Si hakikisho. Jibu STOP kujitoa."
        )
    else:
        msg = (
            f"{comm['en']} {mkt}: Now KES {current_kes_kg:.0f}/kg. "
            f"{horizon_weeks}w est: KES {forecast_kes_kg:.0f}/kg. "
            f"Not a guarantee. Reply STOP to opt out."
        )

    if len(msg) > 160:
        msg = msg[:157] + "..."
    assert not _UNSAFE_CLAIMS_RE.search(
        msg.replace("Si hakikisho", "").replace("Not a guarantee", "")
    )
    return msg


def format_whatsapp_forecast(
    *,
    commodity: str,
    market: str,
    county: str,
    current_kes_kg: float,
    forecast_kes_kg: float,
    q10_kes_kg: float,
    q90_kes_kg: float,
    horizon_weeks: int,
    best_market: str | None = None,
    best_net_kes_kg: float | None = None,
    language: str = "en",
) -> str:
    """Format a detailed WhatsApp message in English or Swahili with uncertainty range."""
    comm = COMMODITY_NAMES.get(
        commodity.lower(), {"en": commodity.title(), "sw": commodity.title()}
    )
    mkt = _clean_field(market, 32)
    cnty = _clean_field(county, 24)
    lang = "sw" if language.lower().startswith("sw") else "en"

    if lang == "sw":
        lines = [
            f"*Taarifa ya Bei: {comm['sw']} ({mkt}, {cnty})*",
            f"- Bei ya sasa: KES {current_kes_kg:.1f}/kg",
            f"- Makadirio ({horizon_weeks} wiki): KES {forecast_kes_kg:.1f}/kg "
            f"(Kiwango: KES {q10_kes_kg:.1f} - {q90_kes_kg:.1f}/kg)",
        ]
        if best_market and best_net_kes_kg is not None:
            lines.append(
                f"- Soko bora (baada ya usafiri): {_clean_field(best_market, 28)} "
                f"(~KES {best_net_kes_kg:.1f}/kg)"
            )
        lines.append("_Haya ni makadirio ya takwimu, si uhakika wa bei. Tuma STOP kujitoa._")
        return "\n".join(lines)

    lines = [
        f"*Price Update: {comm['en']} ({mkt}, {cnty})*",
        f"- Current price: KES {current_kes_kg:.1f}/kg",
        f"- {horizon_weeks}-week forecast: KES {forecast_kes_kg:.1f}/kg "
        f"(Range: KES {q10_kes_kg:.1f} - {q90_kes_kg:.1f}/kg)",
    ]
    if best_market and best_net_kes_kg is not None:
        lines.append(
            f"- Top nearby option (net of transport): {_clean_field(best_market, 28)} "
            f"(~KES {best_net_kes_kg:.1f}/kg)"
        )
    lines.append("_Statistical forecast, not a price guarantee. Reply STOP to unsubscribe._")
    return "\n".join(lines)
