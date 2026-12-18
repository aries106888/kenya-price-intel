"""Server-side USSD state machine in English and Swahili with strict input sanitization."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

_SAFE_INPUT_RE = re.compile(r"[^A-Za-z0-9*# ]")

COMMODITY_MENU = {"1": "maize", "2": "beans", "3": "potatoes"}


@dataclass
class UssdSessionState:
    session_id: str
    step: str = "lang"
    language: str = "en"
    commodity: str = "maize"


class UssdEngine:
    """In-memory / server-side USSD menu handler with hard length limits."""

    def __init__(self, features_df: pd.DataFrame) -> None:
        self.df = features_df
        self._sessions: dict[str, UssdSessionState] = {}

    @staticmethod
    def _sanitize(raw: str) -> str:
        cleaned = _SAFE_INPUT_RE.sub("", raw or "").strip()
        return cleaned[:32]

    def handle(self, session_id: str, text: str) -> str:
        sid = self._sanitize(session_id) or "default"
        user_in = self._sanitize(text)
        parts = [p for p in user_in.split("*") if p != ""]

        if not parts:
            self._sessions[sid] = UssdSessionState(session_id=sid, step="lang")
            return "CON Kenya Food Prices\n1. English\n2. Kiswahili"

        lang = "sw" if parts[0] == "2" else "en"
        if len(parts) == 1:
            if lang == "sw":
                return "CON Chagua zao:\n1. Mahindi\n2. Maharagwe\n3. Viazi"
            return "CON Select commodity:\n1. Maize\n2. Beans\n3. Potatoes"

        comm = COMMODITY_MENU.get(parts[1])
        if comm is None:
            return "END Invalid choice." if lang == "en" else "END Chaguo batili."

        if len(parts) == 2:
            if lang == "sw":
                return "CON Andika jina la kaunti (mfano: Nairobi, Nakuru, Kisumu):"
            return "CON Enter county name (e.g. Nairobi, Nakuru, Kisumu):"

        county_q = parts[2].lower()
        sub = self.df[
            (self.df["commodity"].str.lower() == comm)
            & (self.df["county"].str.lower().str.contains(county_q, regex=False))
        ].sort_values("week_start")

        if sub.empty:
            return (
                f"END No recent {comm} data for {parts[2]}."
                if lang == "en"
                else f"END Hakuna data ya {comm} kwa {parts[2]}."
            )

        latest = sub.iloc[-1]
        price = float(latest["price_kes_kg"])
        mkt = str(latest["market"])
        if lang == "sw":
            return f"END {comm.title()} ({mkt}): KES {price:.0f}/kg.\nHii si hakikisho la bei."
        return (
            f"END {comm.title()} ({mkt}): KES {price:.0f}/kg.\n"
            "Forecast/price info is not a guarantee."
        )
