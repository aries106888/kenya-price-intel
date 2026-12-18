"""Strict Pydantic v2 schemas for the Kenya Food Price Intelligence API."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HealthResponse(StrictModel):
    status: str
    environment: str
    model_version: str | None = None
    data_stale_days: int = 0


class ForecastResponse(StrictModel):
    commodity: str
    market: str
    county: str
    origin_week: str
    horizon_weeks: int = Field(ge=1, le=8)
    current_price_kes_kg: float
    forecast_kes_kg: float
    interval_q10_kes_kg: float
    interval_q90_kes_kg: float
    trend: str  # rising, falling, stable
    recommendation: str
    disclaimer: str = "This is a statistical forecast, not a price guarantee."
    model_version: str
    data_stale_days: int = 0


class MarketItem(StrictModel):
    market: str
    county: str
    latest_week: str
    commodities: list[str]


class CommodityItem(StrictModel):
    commodity: str
    display_en: str
    display_sw: str
    unit: str = "KES/kg"


class AdviceResponse(StrictModel):
    commodity: str
    county: str | None = None
    best_market: str
    best_market_county: str
    expected_price_kes_kg: float
    transport_cost_kes_kg: float
    net_expected_kes_kg: float
    action: str  # sell, hold, monitor
    confidence: str
    evidence: str
    disclaimer: str = "This is a forecast-based estimate, not a price guarantee."


class AnomalyItem(StrictModel):
    id: int
    detected_at: str
    week_start: str
    commodity: str
    market: str
    county: str
    severity: str
    anomaly_type: str
    score: float
    confidence: float
    explanation: str
    status: str


class PipelineSourceStatus(StrictModel):
    source: str
    last_run_at: str
    last_success_at: str | None
    status: str
    records_ingested: int
    stale_days: int
    error_message: str | None = None


class PipelineStatusResponse(StrictModel):
    overall_status: str
    sources: list[PipelineSourceStatus]
