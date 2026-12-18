"""End-to-end simulator tests for Phase 10: subscribe, alert gate, STOP, USSD, county export."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from sqlalchemy.orm import Session
from src.db.session import create_db_engine, init_db
from src.messaging.adapters import SimulatorAdapter
from src.messaging.subscriptions import (
    approve_and_dispatch_alert,
    delete_subscriber_data,
    enqueue_alert,
    handle_stop,
    subscribe_phone,
)
from src.messaging.ussd import UssdEngine
from src.recommend.county_officials import export_county_weekly_summary


def test_end_to_end_kenyan_access_simulator(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test_access.db'}")
    init_db(engine)

    with Session(bind=engine) as db:
        sub_res = subscribe_phone(
            db,
            phone="+254712345678",
            commodity="maize",
            county="Nairobi",
            language="sw",
        )
        assert sub_res["status"] == "subscribed"

        # High-severity alert goes to pending_review
        alert = enqueue_alert(
            db,
            commodity="maize",
            county="Nairobi",
            severity="high",
            message_en="Maize Nairobi alert: price spike detected. Not a guarantee.",
            message_sw="Mahindi Nairobi: bei imepanda ghafla. Si hakikisho. Jibu STOP kujitoa.",
        )
        assert alert.status == "pending_review"

        sim = SimulatorAdapter()
        dispatch = approve_and_dispatch_alert(db, alert_id=alert.id, reviewer="admin", adapter=sim)
        assert dispatch["recipients"] == 1
        assert len(sim.sent_log) == 1
        assert "Mahindi Nairobi" in sim.sent_log[0]["message"]

        # STOP unsubscribes instantly
        stop_res = handle_stop(db, "+254712345678")
        assert stop_res["active"] is False

        # Erasure deletes record
        assert delete_subscriber_data(db, "+254712345678") is True

        print("SIMULATOR_LOG:", sim.sent_log[0])

    # USSD session test on real features
    df = pd.read_parquet("data/processed/features_weekly.parquet")
    ussd = UssdEngine(df)
    assert ussd.handle("sess1", "").startswith("CON Kenya Food Prices")
    assert "Chagua zao" in ussd.handle("sess1", "2")
    assert "kaunti" in ussd.handle("sess1", "2*1")
    final = ussd.handle("sess1", "2*1*Nairobi")
    assert final.startswith("END Maize")
    assert "KES" in final
    print("USSD_FINAL:", final)

    exports = export_county_weekly_summary(df, county="Nairobi", output_dir=tmp_path)
    assert exports["csv"].is_file()
    assert exports["report"].is_file()
