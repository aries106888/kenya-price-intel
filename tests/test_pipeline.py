"""Tests for Phase 6 pipeline provenance, quarantine, locking, and graceful degradation."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from filelock import FileLock
from sqlalchemy.orm import Session
from src.db.models import PipelineHealth, PriceRecord
from src.db.session import create_db_engine, init_db
from src.pipeline.jobs import ingest_price_dataframe, run_locked_source_job


def _make_session(tmp_path: Path) -> Session:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test_pipe.db'}")
    init_db(engine)
    return Session(bind=engine)


def test_provenance_dedup_and_10x_quarantine(tmp_path: Path) -> None:
    with _make_session(tmp_path) as db:
        df = pd.DataFrame(
            [
                {
                    "date": "2026-12-18",
                    "commodity": "maize",
                    "market": "Wakulima",
                    "county": "Nairobi",
                    "wholesale_price": 50.0,
                    "retail_price": 60.0,
                    "fetched_at": "2026-12-18T10:00:00Z",
                    "raw_hash": "hash1",
                },
                {
                    "date": "2026-12-18",
                    "commodity": "maize",
                    "market": "Wakulima",
                    "county": "Nairobi",
                    "wholesale_price": 50.0,
                    "retail_price": 60.0,
                    "fetched_at": "2026-12-18T10:00:00Z",
                    "raw_hash": "hash1",
                },
                {
                    "date": "2026-12-18",
                    "commodity": "maize",
                    "market": "Gikomba",
                    "county": "Nairobi",
                    "wholesale_price": 900.0,
                    "retail_price": 900.0,
                    "fetched_at": "2026-12-18T10:00:00Z",
                    "raw_hash": "hash2",
                },
            ]
        )
        ins, quar = ingest_price_dataframe(df, source="kamis", db=db)
        assert ins == 1
        assert quar == 1
        rows = db.query(PriceRecord).all()
        assert len(rows) == 2


def test_failure_injection_graceful_degradation(tmp_path: Path) -> None:
    with _make_session(tmp_path) as db:
        good_df = pd.DataFrame(
            [
                {
                    "date": "2026-12-18",
                    "commodity": "maize",
                    "market": "Wakulima",
                    "county": "Nairobi",
                    "retail_price": 60.0,
                    "raw_hash": "h1",
                }
            ]
        )
        res_ok = run_locked_source_job(
            source="kamis",
            fetch_fn=lambda: good_df,
            db=db,
            lock_dir=tmp_path / "locks",
        )
        assert res_ok["status"] == "ok"

        def _failing_fetch() -> pd.DataFrame:
            raise ConnectionError("Simulated upstream outage")

        res_fail = run_locked_source_job(
            source="kamis",
            fetch_fn=_failing_fetch,
            db=db,
            lock_dir=tmp_path / "locks",
        )
        assert res_fail["status"] == "failed"

        # Last good data is preserved in DB and health records failure
        assert db.query(PriceRecord).filter(PriceRecord.validation_status == "valid").count() == 1
        health = db.query(PipelineHealth).filter(PipelineHealth.source == "kamis").first()
        assert health is not None
        assert health.status == "failed"
        assert "ConnectionError" in (health.error_message or "")


def test_job_lock_prevents_concurrent_run(tmp_path: Path) -> None:
    lock_dir = tmp_path / "locks"
    lock_dir.mkdir(parents=True, exist_ok=True)
    with _make_session(tmp_path) as db, FileLock(str(lock_dir / "kamis.lock")):
        res = run_locked_source_job(
            source="kamis",
            fetch_fn=pd.DataFrame,
            db=db,
            lock_dir=lock_dir,
        )
        assert res["status"] == "skipped_locked"
