"""FastAPI application for Kenya Food Price Intelligence Platform."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from src.api.deps import Principal, get_current_principal, is_production, rate_limit_check
from src.api.schemas import (
    AdviceResponse,
    AnomalyItem,
    CommodityItem,
    ForecastResponse,
    HealthResponse,
    MarketItem,
    PipelineSourceStatus,
    PipelineStatusResponse,
)
from src.db.models import AnomalyEvent, PipelineHealth
from src.db.session import SessionLocal, get_db, init_db
from src.features.build_features import FEATURE_COLUMNS
from src.features.clean import load_commodity_config
from src.learning.autonomy import validate_forecast_output
from src.models.artifacts import verify_and_load_booster, verify_manifest
from src.security.auth import verify_api_key
from src.security.middleware import SecurityHeadersMiddleware, SlidingWindowRateLimiter

FEATURES_PATH = Path("data/processed/features_weekly.parquet")
MANIFEST_PATH = Path("models/manifest.json")


def _load_features_df() -> pd.DataFrame:
    if not FEATURES_PATH.is_file():
        return pd.DataFrame()
    return pd.read_parquet(FEATURES_PATH)


def _compute_stale_days(df: pd.DataFrame) -> int:
    if df.empty or "week_start" not in df.columns:
        return 999
    latest = pd.to_datetime(df["week_start"], errors="coerce").max()
    if pd.isna(latest):
        return 999
    delta = (datetime.now(UTC).date() - latest.date()).days
    return max(0, int(delta))


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    init_db()
    yield


def _api_key_verifier(raw_key: str) -> Principal | None:
    with SessionLocal() as db:
        return verify_api_key(db, raw_key)


def create_app() -> FastAPI:
    prod = is_production()
    app = FastAPI(
        title="Kenya Food Price Intelligence API",
        version="0.1.0",
        lifespan=_lifespan,
        docs_url=None if prod else "/docs",
        redoc_url=None if prod else "/redoc",
        openapi_url=None if prod else "/openapi.json",
    )
    app.state.rate_limiter = SlidingWindowRateLimiter()
    app.state.api_key_verifier = _api_key_verifier

    allowed_origins = [
        o.strip()
        for o in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:8501").split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )
    app.add_middleware(SecurityHeadersMiddleware)

    @app.exception_handler(Exception)
    async def _generic_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        # Never leak stack traces or internal file paths
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Please try again later."},
        )

    @app.get("/health", response_model=HealthResponse, dependencies=[Depends(rate_limit_check)])
    def health() -> HealthResponse:
        df = _load_features_df()
        version = None
        if MANIFEST_PATH.is_file():
            try:
                version = str(verify_manifest(MANIFEST_PATH).get("version"))
            except Exception:
                version = "unverified"
        return HealthResponse(
            status="ok",
            environment=os.environ.get("APP_ENV", "development"),
            model_version=version,
            data_stale_days=_compute_stale_days(df),
        )

    @app.get(
        "/commodities", response_model=list[CommodityItem], dependencies=[Depends(rate_limit_check)]
    )
    def list_commodities() -> list[CommodityItem]:
        cfg = load_commodity_config()
        return [
            CommodityItem(
                commodity=k,
                display_en=str(v.get("display_en", k.title())),
                display_sw=str(v.get("display_sw", k.title())),
            )
            for k, v in cfg.items()
        ]

    @app.get("/markets", response_model=list[MarketItem], dependencies=[Depends(rate_limit_check)])
    def list_markets(
        county: str | None = Query(default=None, max_length=64),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> list[MarketItem]:
        df = _load_features_df()
        if df.empty:
            return []
        if county:
            df = df[df["county"].str.lower() == county.strip().lower()]
        grouped = (
            df.groupby(["market", "county"], as_index=False)
            .agg(
                latest_week=("week_start", "max"),
                commodities=("commodity", lambda s: sorted(s.unique().tolist())),
            )
            .sort_values(["county", "market"])
            .head(limit)
        )
        return [
            MarketItem(
                market=str(r["market"]),
                county=str(r["county"]),
                latest_week=str(r["latest_week"]),
                commodities=list(r["commodities"]),
            )
            for _, r in grouped.iterrows()
        ]

    @app.get("/forecast", response_model=ForecastResponse, dependencies=[Depends(rate_limit_check)])
    def get_forecast(
        commodity: str = Query(..., min_length=2, max_length=32),
        market: str = Query(..., min_length=2, max_length=64),
        horizon: int = Query(default=1, ge=1, le=8),
        _principal: Principal = Depends(get_current_principal),  # noqa: B008
    ) -> ForecastResponse:
        df = _load_features_df()
        if df.empty:
            raise HTTPException(status_code=503, detail="Price dataset not yet available.")

        comm_norm = commodity.strip().lower()
        mkt_norm = market.strip().lower()
        sub = df[
            (df["commodity"].str.lower() == comm_norm) & (df["market"].str.lower() == mkt_norm)
        ].sort_values("week_start")
        if sub.empty:
            raise HTTPException(status_code=404, detail="Market or commodity not found.")

        latest_row = sub.iloc[[-1]]
        feat_cols = [c for c in FEATURE_COLUMNS if c in latest_row.columns]
        X = latest_row[feat_cols]

        manifest = verify_manifest(MANIFEST_PATH)
        version = str(manifest.get("version", "v1"))
        p50_model = verify_and_load_booster(
            f"{comm_norm}_h{horizon}_p50", manifest_path=MANIFEST_PATH
        )
        q10_model = verify_and_load_booster(
            f"{comm_norm}_h{horizon}_q10", manifest_path=MANIFEST_PATH
        )
        q90_model = verify_and_load_booster(
            f"{comm_norm}_h{horizon}_q90", manifest_path=MANIFEST_PATH
        )

        curr = float(latest_row["price_kes_kg"].iloc[0])
        pred_p50 = float(p50_model.predict(X)[0])
        pred_q10 = float(q10_model.predict(X)[0])
        pred_q90 = float(q90_model.predict(X)[0])

        # Unsupervised output guard: reject bad model output and fall back to safe values
        fallback_used = False
        if not validate_forecast_output(pred_p50, curr)[0]:
            pred_p50 = curr
            fallback_used = True
        if not validate_forecast_output(pred_q10, curr)[0]:
            pred_q10 = pred_p50
            fallback_used = True
        if not validate_forecast_output(pred_q90, curr)[0]:
            pred_q90 = pred_p50
            fallback_used = True
        low_b, high_b = min(pred_q10, pred_p50, pred_q90), max(pred_q10, pred_p50, pred_q90)

        pct = ((pred_p50 - curr) / curr * 100.0) if curr > 0 else 0.0
        mkt_name = str(latest_row["market"].iloc[0])
        if pct >= 3.0:
            trend = "rising"
            rec = (
                f"Prices in {mkt_name} may rise ~{pct:.1f}% over {horizon}w; "
                "consider holding if storage allows."
            )
        elif pct <= -3.0:
            trend = "falling"
            rec = (
                f"Prices in {mkt_name} may ease ~{abs(pct):.1f}% over {horizon}w; "
                "selling sooner may reduce downside."
            )
        else:
            trend = "stable"
            rec = f"Prices in {mkt_name} are projected to stay relatively stable over {horizon}w."

        return ForecastResponse(
            commodity=comm_norm,
            market=str(latest_row["market"].iloc[0]),
            county=str(latest_row["county"].iloc[0]),
            origin_week=str(latest_row["week_start"].iloc[0]),
            horizon_weeks=horizon,
            current_price_kes_kg=round(curr, 2),
            forecast_kes_kg=round(pred_p50, 2),
            interval_q10_kes_kg=round(low_b, 2),
            interval_q90_kes_kg=round(high_b, 2),
            trend=trend,
            recommendation=rec + (" (Safe fallback applied.)" if fallback_used else ""),
            model_version=version,
            data_stale_days=_compute_stale_days(df),
        )

    @app.get("/advice", response_model=AdviceResponse, dependencies=[Depends(rate_limit_check)])
    def get_advice(
        commodity: str = Query(..., min_length=2, max_length=32),
        county: str | None = Query(default=None, max_length=64),
        transport_cost_kes_kg: float = Query(default=3.0, ge=0.0, le=50.0),
    ) -> AdviceResponse:
        df = _load_features_df()
        if df.empty:
            raise HTTPException(status_code=503, detail="Price dataset not yet available.")
        comm_norm = commodity.strip().lower()
        sub = df[df["commodity"].str.lower() == comm_norm].copy()
        if county:
            c_sub = sub[sub["county"].str.lower() == county.strip().lower()]
            if not c_sub.empty:
                sub = c_sub
        if sub.empty:
            raise HTTPException(status_code=404, detail="No market data for requested commodity.")

        latest = sub.sort_values("week_start").groupby("market", as_index=False).last()
        latest["net_price"] = latest["price_kes_kg"] - transport_cost_kes_kg
        best = latest.sort_values("net_price", ascending=False).iloc[0]

        exp_price = float(best["price_kes_kg"])
        net_price = float(best["net_price"])
        return AdviceResponse(
            commodity=comm_norm,
            county=county,
            best_market=str(best["market"]),
            best_market_county=str(best["county"]),
            expected_price_kes_kg=round(exp_price, 2),
            transport_cost_kes_kg=round(transport_cost_kes_kg, 2),
            net_expected_kes_kg=round(net_price, 2),
            action="sell" if net_price > float(latest["net_price"].median()) else "monitor",
            confidence="medium",
            evidence=(
                f"Based on latest weekly median of {exp_price:.2f} KES/kg in {best['market']} "
                f"({best['county']}) minus {transport_cost_kes_kg:.2f} KES/kg transport assumption."
            ),
        )

    @app.get(
        "/anomalies", response_model=list[AnomalyItem], dependencies=[Depends(rate_limit_check)]
    )
    def list_anomalies(
        commodity: str | None = Query(default=None, max_length=32),
        county: str | None = Query(default=None, max_length=64),
        severity: str | None = Query(default=None, pattern="^(low|medium|high)$"),
        limit: int = Query(default=50, ge=1, le=200),
        db: Session = Depends(get_db),  # noqa: B008
    ) -> list[AnomalyItem]:
        q = db.query(AnomalyEvent)
        if commodity:
            q = q.filter(AnomalyEvent.commodity == commodity.strip().lower())
        if county:
            q = q.filter(AnomalyEvent.county.ilike(county.strip()))
        if severity:
            q = q.filter(AnomalyEvent.severity == severity)
        rows = q.order_by(AnomalyEvent.id.desc()).limit(limit).all()
        return [
            AnomalyItem(
                id=r.id,
                detected_at=r.detected_at,
                week_start=r.week_start,
                commodity=r.commodity,
                market=r.market,
                county=r.county,
                severity=r.severity,
                anomaly_type=r.anomaly_type,
                score=r.score,
                confidence=r.confidence,
                explanation=r.explanation,
                status=r.status,
            )
            for r in rows
        ]

    @app.get(
        "/anomalies/{anomaly_id}",
        response_model=AnomalyItem,
        dependencies=[Depends(rate_limit_check)],
    )
    def get_anomaly(anomaly_id: int, db: Session = Depends(get_db)) -> AnomalyItem:  # noqa: B008
        row = db.query(AnomalyEvent).filter(AnomalyEvent.id == anomaly_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Anomaly not found.")
        return AnomalyItem(
            id=row.id,
            detected_at=row.detected_at,
            week_start=row.week_start,
            commodity=row.commodity,
            market=row.market,
            county=row.county,
            severity=row.severity,
            anomaly_type=row.anomaly_type,
            score=row.score,
            confidence=row.confidence,
            explanation=row.explanation,
            status=row.status,
        )

    @app.get(
        "/pipeline/status",
        response_model=PipelineStatusResponse,
        dependencies=[Depends(rate_limit_check)],
    )
    def pipeline_status(db: Session = Depends(get_db)) -> PipelineStatusResponse:  # noqa: B008
        rows = db.query(PipelineHealth).order_by(PipelineHealth.source).all()
        sources = [
            PipelineSourceStatus(
                source=r.source,
                last_run_at=r.last_run_at,
                last_success_at=r.last_success_at,
                status=r.status,
                records_ingested=r.records_ingested,
                stale_days=r.stale_days,
                error_message=r.error_message,
            )
            for r in rows
        ]
        overall = "ok"
        if any(s.status == "failed" for s in sources):
            overall = "degraded"
        elif not sources:
            overall = "not_initialized"
        return PipelineStatusResponse(overall_status=overall, sources=sources)

    @app.get("/ml/telemetry", dependencies=[Depends(rate_limit_check)])
    def ml_telemetry() -> dict[str, object]:
        import json

        telemetry_file = Path("reports/ml_telemetry.json")
        if not telemetry_file.is_file():
            raise HTTPException(
                status_code=404,
                detail="ML telemetry not generated yet. Run self-improvement cycle first.",
            )
        data: dict[str, object] = json.loads(telemetry_file.read_text(encoding="utf-8"))
        return data

    @app.get(
        "/architecture/stats",
        dependencies=[Depends(rate_limit_check)],
    )
    def architecture_stats(db: Session = Depends(get_db)) -> dict[str, object]:  # noqa: B008
        import json

        df = _load_features_df()
        features_stats: dict[str, object] = {"rows": 0, "columns": 0, "commodities": {}}
        if not df.empty:
            features_stats = {
                "rows": int(len(df)),
                "columns": int(len(df.columns)),
                "first_week": str(pd.to_datetime(df["week_start"], errors="coerce").min())[:10],
                "last_week": str(pd.to_datetime(df["week_start"], errors="coerce").max())[:10],
                "commodities": {str(k): int(v) for k, v in df["commodity"].value_counts().items()},
                "feature_count": int(len(FEATURE_COLUMNS)),
            }

        raw_weekly = Path("data/processed/weekly_prices.csv")
        quarantined = Path("data/processed/quarantined_prices.csv")
        features_stats["weekly_price_rows"] = (
            max(0, len(raw_weekly.read_text(encoding="utf-8").splitlines()) - 1)
            if raw_weekly.is_file()
            else 0
        )
        features_stats["quarantined_rows"] = (
            max(0, len(quarantined.read_text(encoding="utf-8").splitlines()) - 1)
            if quarantined.is_file()
            else 0
        )

        rows = db.query(PipelineHealth).order_by(PipelineHealth.source).all()
        sources = [
            {
                "source": r.source,
                "status": r.status,
                "records_ingested": int(r.records_ingested or 0),
                "last_success_at": str(r.last_success_at) if r.last_success_at else None,
                "stale_days": int(r.stale_days or 0),
            }
            for r in rows
        ]

        manifest_version = None
        artifacts: dict[str, dict[str, object]] = {}
        artifact_bytes = 0
        if MANIFEST_PATH.is_file():
            try:
                manifest = verify_manifest(MANIFEST_PATH)
                manifest_version = str(manifest.get("version"))
                for name, info in (manifest.get("artifacts") or {}).items():
                    path = Path(info.get("path", ""))
                    size = path.stat().st_size if path.is_file() else 0
                    artifact_bytes += size
                    artifacts[str(name)] = {
                        "path": str(info.get("path")),
                        "bytes": int(size),
                        "verified": True,
                    }
            except Exception:
                manifest_version = "unverified"

        models: list[dict[str, object]] = []
        for key, info in sorted(artifacts.items()):
            parts = key.split("_")
            if len(parts) == 3 and parts[1].startswith("h"):
                models.append(
                    {
                        "name": key,
                        "commodity": parts[0],
                        "horizon": int(parts[1][1:]),
                        "quantile": parts[2],
                        "bytes": info["bytes"],
                    }
                )

        telemetry: dict[str, object] = {}
        telemetry_file = Path("reports/ml_telemetry.json")
        if telemetry_file.is_file():
            telemetry = json.loads(telemetry_file.read_text(encoding="utf-8"))
            telemetry.pop("commodities", None)

        return {
            "generated_at": datetime.now(UTC).isoformat(),
            "features": features_stats,
            "ingestion": {
                "sources": sources,
                "total_records": int(sum(s["records_ingested"] for s in sources)),
            },
            "models": {
                "manifest_version": manifest_version,
                "total_artifacts": len(artifacts),
                "total_bytes": int(artifact_bytes),
                "items": models,
            },
            "self_improve": telemetry,
            "runtime": {
                "environment": os.environ.get("APP_ENV", "development"),
                "data_stale_days": _compute_stale_days(df),
            },
        }

    @app.get("/architecture")
    def architecture_view() -> object:
        from fastapi.responses import HTMLResponse

        html_file = Path("dashboard/architecture.html")
        if not html_file.is_file():
            raise HTTPException(status_code=404, detail="Architecture view not found.")
        return HTMLResponse(content=html_file.read_text(encoding="utf-8"))

    return app


app: FastAPI = create_app()
