"""Tests for Phase 8 market recommendations and weekly owner improvement report."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from src.recommend.market_advice import generate_market_advice
from src.recommend.weekly_report import generate_weekly_improvement_report


def test_market_advice_and_weekly_report(tmp_path: Path) -> None:
    df = pd.read_parquet("data/processed/features_weekly.parquet")
    advice = generate_market_advice(df, commodity="maize", transport_cost_kes_kg=3.0)
    assert "seller_best_market" in advice
    assert "buyer_lowest_market" in advice
    assert "not a guarantee" in advice["disclaimer"].lower()

    report_path = generate_weekly_improvement_report(reports_dir=tmp_path)
    assert report_path.is_file()
    content = report_path.read_text(encoding="utf-8")
    assert "Worst Performing Segments" in content
    assert "Ranked Next Experiments" in content
