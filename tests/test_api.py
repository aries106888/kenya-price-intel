"""API integration tests for Phase 4 endpoints and validation."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from src.api.app import create_app


def test_api_endpoints_and_validation() -> None:
    app = create_app()
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_comm = client.get("/commodities")
        assert r_comm.status_code == 200
        assert len(r_comm.json()) >= 3

        r_mkts = client.get("/markets?limit=5")
        assert r_mkts.status_code == 200
        mkts = r_mkts.json()
        assert len(mkts) > 0

        first_mkt = mkts[0]["market"]
        first_comm = mkts[0]["commodities"][0]
        r_fc = client.get(f"/forecast?commodity={first_comm}&market={first_mkt}&horizon=4")
        assert r_fc.status_code == 200
        fc = r_fc.json()
        assert fc["interval_q10_kes_kg"] <= fc["interval_q90_kes_kg"]
        assert "not a price guarantee" in fc["disclaimer"].lower()

        r_adv = client.get(f"/advice?commodity={first_comm}")
        assert r_adv.status_code == 200
        assert "best_market" in r_adv.json()

        r_anom = client.get("/anomalies")
        assert r_anom.status_code == 200

        r_anom_missing = client.get("/anomalies/999999")
        assert r_anom_missing.status_code == 404

        r_pipe = client.get("/pipeline/status")
        assert r_pipe.status_code == 200

        # Invalid horizon rejected by Pydantic
        r_bad = client.get(f"/forecast?commodity={first_comm}&market={first_mkt}&horizon=99")
        assert r_bad.status_code == 422

        print("SAMPLE_FORECAST:", json.dumps(fc))
        print("SAMPLE_ADVICE:", json.dumps(r_adv.json()))
