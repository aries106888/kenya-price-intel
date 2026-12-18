"""Phase 6 ingestion jobs with locking, provenance, validation, and graceful degradation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from filelock import FileLock, Timeout
from sqlalchemy.orm import Session

from src.db.models import PipelineHealth, PriceRecord
from src.features.clean import load_commodity_config
from src.scrapers.kamis import scrape_kamis
from src.scrapers.nasa_power import scrape_nasa_power
from src.scrapers.worldbank_rtfp import fetch_worldbank_wfp


def _update_health(
    db: Session,
    *,
    source: str,
    status: str,
    records_ingested: int,
    stale_days: int,
    error_message: str | None = None,
    success: bool = False,
) -> None:
    now_iso = datetime.now(UTC).isoformat()
    row = db.query(PipelineHealth).filter(PipelineHealth.source == source).first()
    if row is None:
        row = PipelineHealth(
            source=source,
            last_run_at=now_iso,
            last_success_at=now_iso if success else None,
            status=status,
            records_ingested=records_ingested,
            stale_days=stale_days,
            error_message=error_message,
        )
        db.add(row)
    else:
        row.last_run_at = now_iso
        if success:
            row.last_success_at = now_iso
            row.records_ingested += records_ingested
        row.status = status
        row.stale_days = stale_days
        row.error_message = error_message
    db.commit()


def ingest_price_dataframe(df: pd.DataFrame, *, source: str, db: Session) -> tuple[int, int]:
    """Validate, deduplicate, and append price rows with provenance; quarantine anomalies."""
    if df.empty:
        return 0, 0
    cfg = load_commodity_config()

    # Existing keys for append-only deduplication
    existing: set[tuple[str, str, str, str]] = {
        (str(r[0]), str(r[1]), str(r[2]), str(r[3]))
        for r in db.query(
            PriceRecord.date, PriceRecord.commodity, PriceRecord.market, PriceRecord.source
        )
        .filter(PriceRecord.source == source)
        .all()
    }

    # Commodity medians for 10x jump check
    valid_vals = pd.to_numeric(df.get("retail_price", df.get("price")), errors="coerce").dropna()
    global_med = float(valid_vals.median()) if not valid_vals.empty else None

    inserted = 0
    quarantined = 0
    now_iso = datetime.now(UTC).isoformat()

    for _, row in df.iterrows():
        date_str = str(row.get("date", "")).strip()
        comm = str(row.get("commodity", "")).strip().lower()
        mkt = str(row.get("market", "")).strip()
        county = str(row.get("county", "")).strip()
        if not date_str or not comm or not mkt:
            continue

        key = (date_str, comm, mkt, source)
        if key in existing:
            continue
        existing.add(key)

        w_val = pd.to_numeric(row.get("wholesale_price"), errors="coerce")
        r_val = pd.to_numeric(row.get("retail_price", row.get("price")), errors="coerce")
        p_val = float(r_val) if pd.notna(r_val) else (float(w_val) if pd.notna(w_val) else None)

        bounds = cfg.get(comm, {}).get("plausible_kes_per_kg", {"min": 5.0, "max": 1000.0})
        status = "valid"
        reason = None
        if p_val is None or p_val <= 0:
            status = "quarantined"
            reason = "missing_or_non_positive"
        elif p_val < float(bounds["min"]) or p_val > float(bounds["max"]):
            status = "quarantined"
            reason = f"out_of_plausible_range[{bounds['min']},{bounds['max']}]"
        elif global_med and (p_val > 10.0 * global_med or p_val < 0.1 * global_med):
            status = "quarantined"
            reason = f"10x_jump_vs_median({global_med:.2f})"

        if status == "quarantined":
            quarantined += 1
        else:
            inserted += 1

        db.add(
            PriceRecord(
                date=date_str,
                commodity=comm,
                market=mkt,
                county=county,
                wholesale_kes_kg=float(w_val) if pd.notna(w_val) else None,
                retail_kes_kg=float(r_val) if pd.notna(r_val) else None,
                price_kes_kg=p_val,
                source=source,
                fetched_at=str(row.get("fetched_at", now_iso)),
                raw_hash=str(row.get("raw_hash", "")),
                validation_status=status,
                quarantine_reason=reason,
            )
        )

    db.commit()
    return inserted, quarantined


def run_locked_source_job(
    *,
    source: str,
    fetch_fn: Callable[[], pd.DataFrame],
    db: Session,
    lock_dir: Path = Path("data/locks"),
    ingest_prices: bool = True,
) -> dict[str, object]:
    """Run an ingestion job under a non-blocking file lock with graceful degradation."""
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = FileLock(str(lock_dir / f"{source}.lock"), timeout=0.1)
    try:
        with lock:
            df = fetch_fn()
            inserted = 0
            quarantined = 0
            if ingest_prices and isinstance(df, pd.DataFrame):
                inserted, quarantined = ingest_price_dataframe(df, source=source, db=db)
            else:
                inserted = len(df) if isinstance(df, pd.DataFrame) else 0
            _update_health(
                db,
                source=source,
                status="ok",
                records_ingested=inserted,
                stale_days=0,
                error_message=None,
                success=True,
            )
            return {
                "source": source,
                "status": "ok",
                "inserted": inserted,
                "quarantined": quarantined,
            }
    except Timeout:
        return {"source": source, "status": "skipped_locked", "inserted": 0}
    except Exception as exc:
        # Graceful degradation: keep last good data, mark source failed with reason
        row = db.query(PipelineHealth).filter(PipelineHealth.source == source).first()
        stale_days = 1
        if row and row.last_success_at:
            try:
                last_dt = datetime.fromisoformat(row.last_success_at)
                stale_days = max(0, (datetime.now(UTC) - last_dt).days)
            except ValueError:
                stale_days = 1
        _update_health(
            db,
            source=source,
            status="failed",
            records_ingested=0,
            stale_days=stale_days,
            error_message=f"{type(exc).__name__}: {str(exc)[:200]}",
            success=False,
        )
        return {"source": source, "status": "failed", "error": type(exc).__name__}


def run_all_once(db: Session) -> list[dict[str, object]]:
    """Execute KAMIS, NASA POWER, and WFP/World Bank ingestion jobs once."""
    return [
        run_locked_source_job(source="kamis", fetch_fn=scrape_kamis, db=db, ingest_prices=True),
        run_locked_source_job(
            source="nasa_power", fetch_fn=scrape_nasa_power, db=db, ingest_prices=False
        ),
        run_locked_source_job(
            source="worldbank_wfp", fetch_fn=fetch_worldbank_wfp, db=db, ingest_prices=True
        ),
    ]
