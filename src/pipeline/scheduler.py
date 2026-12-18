"""APScheduler entrypoint for periodic polling of food price and weather sources."""

from __future__ import annotations

from apscheduler.schedulers.blocking import BlockingScheduler

from src.db.session import SessionLocal, init_db
from src.learning.autonomy import run_model_health_check, run_unsupervised_cycle
from src.pipeline.jobs import run_locked_source_job
from src.scrapers.kamis import scrape_kamis
from src.scrapers.nasa_power import scrape_nasa_power
from src.scrapers.worldbank_rtfp import fetch_worldbank_wfp


def _job_kamis() -> None:
    with SessionLocal() as db:
        run_locked_source_job(source="kamis", fetch_fn=scrape_kamis, db=db, ingest_prices=True)


def _job_nasa() -> None:
    with SessionLocal() as db:
        run_locked_source_job(
            source="nasa_power", fetch_fn=scrape_nasa_power, db=db, ingest_prices=False
        )


def _job_worldbank() -> None:
    with SessionLocal() as db:
        run_locked_source_job(
            source="worldbank_wfp", fetch_fn=fetch_worldbank_wfp, db=db, ingest_prices=True
        )


def _job_self_improve() -> None:
    run_unsupervised_cycle(run_self_improve=True)


def _job_autonomy_check() -> None:
    run_model_health_check()


def create_scheduler() -> BlockingScheduler:
    """Create APScheduler with ingestion jobs and unsupervised ML jobs."""
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(_job_kamis, "interval", hours=6, id="kamis_6h", max_instances=1)
    scheduler.add_job(_job_nasa, "interval", hours=24, id="nasa_daily", max_instances=1)
    scheduler.add_job(_job_worldbank, "interval", days=7, id="worldbank_weekly", max_instances=1)
    scheduler.add_job(
        _job_self_improve, "interval", days=7, id="ml_self_improve_weekly", max_instances=1
    )
    scheduler.add_job(
        _job_autonomy_check, "interval", hours=12, id="ml_autonomy_health_12h", max_instances=1
    )
    return scheduler


def main() -> None:
    init_db()
    # Run one unattended verification right at startup so bad models heal without a human
    _job_autonomy_check()
    scheduler = create_scheduler()
    scheduler.start()


if __name__ == "__main__":
    main()
