# Kenya Food Price Intelligence Platform (Secure by Design)

Production-grade MVP tracking Kenyan food prices, weather, and anomalies, forecasting weekly prices 1 to 8 weeks ahead for **maize**, **beans**, and **potatoes**, and serving farmers, buyers, traders, and county officials with defense-in-depth security.

> **Important**: "Near-real-time" means **scheduled polling** (KAMIS every 6 hours, NASA POWER daily, WFP/World Bank weekly), not streaming, because upstream sources update daily/weekly/monthly. All forecasts are statistical estimates, **not price guarantees**.

## Repository Structure
- `config/` : County coordinates (`counties.yaml`) and commodity configs (`commodities.yaml`).
- `src/scrapers/` : SSRF-safe HTTP client, KAMIS, NASA POWER, and WFP/World Bank fetchers.
- `src/features/` : KES/kg normalization, weekly aggregation, outlier quarantine, leakage-free features.
- `src/models/` : Baselines, multi-horizon LightGBM quantile models, HMAC-signed manifests.
- `src/api/` : FastAPI service with strict Pydantic v2 validation and security middleware.
- `src/pipeline/` : APScheduler polling jobs, locking, provenance, `pipeline_health`, graceful degradation.
- `src/anomaly/` : 3-level anomaly detection (data, price, regional) and evidence-based explainer.
- `src/recommend/` : Market advice engine, county official exports, weekly improvement report.
- `src/learning/` : Drift monitoring (PSI/KS), champion/challenger promotion, rollback, poisoning-resistant feedback.
- `src/messaging/` : EN/SW SMS (<160 chars) & WhatsApp templates, simulator, subscriptions, USSD state machine.
- `src/security/` : API key hashing, lockout, rate limiting, security headers, webhook replay guard, AES-256-GCM phone crypto, hash-chained audit log.
- `dashboard/` : Authenticated internal Streamlit dashboard (Argon2id + TOTP MFA).
- `deploy/` : Hardened non-root `Dockerfile` and `Caddyfile` (TLS 1.2+).
- `docs/` : Master plan, progress tracker, decisions, STRIDE threat model, KAMIS notes, USSD flow, privacy, DPIA, incident response, security report, limitations.

## Quickstart (Windows, Non-Docker)
```powershell
# 1. Create and activate venv
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install hash-pinned dependencies
pip install --require-hashes -r requirements.txt

# 3. Copy environment template and set strong random keys
Copy-Item .env.example .env

# 4. Run Phase 1 real data collection and quality report
$env:PYTHONPATH='.'
python scripts\data_quality_report.py

# 5. Start the API
uvicorn src.api.app:app --host 127.0.0.1 --port 8000

# 6. Start the scheduled polling pipeline (separate terminal)
python -m src.pipeline.scheduler

# 7. Start the internal authenticated dashboard (separate terminal)
$env:ADMIN_DEV_PASSWORD='choose-a-strong-password'  # pragma: allowlist secret
streamlit run dashboard\app.py --server.address 127.0.0.1 --server.port 8501
```

## Docker Compose Deployment
```powershell
Copy-Item .env.example .env
# Edit .env with strong random secrets and POSTGRES_PASSWORD
docker compose up --build -d
```
- Public API is routed through `caddy` (TLS 1.2+, HSTS, body size limit).
- Postgres is internal-only (never exposed to host ports).
- Dashboard binds ONLY to `127.0.0.1:8501`.
- Models directory is mounted read-only (`:ro`) in production containers.

## Operational Runbooks
- **Run full test & security suite**:
  ```powershell
  ruff check src tests dashboard scripts
  mypy src
  bandit -c pyproject.toml -r src dashboard scripts
  pip-audit
  pytest
  ```
- **API fuzzing (Schemathesis)**: `schemathesis run http://127.0.0.1:8000/openapi.json`
- **Backup & restore verification drill**: `python scripts\backup_restore_drill.py`
- **Roll back a model**: call `rollback_model()` from `src.learning.retrain` to restore the verified `models/previous_manifest.json`.
- **Rotate keys**: generate new 32-byte hex values (`python -c "import secrets; print(secrets.token_hex(32))"`), update `.env`/secrets manager, re-sign `models/manifest.json`, and revoke old API keys via `revoke_api_key()`.
- **Incident response & ODPC 72-hour breach procedure**: see [docs/incident_response.md](docs/incident_response.md).

## Compliance & Limitations
- ML design and working agreement: [docs/ML_DESIGN.md](docs/ML_DESIGN.md)
- Threat model: [docs/threat_model.md](docs/threat_model.md)
- Security report: [docs/security_report.md](docs/security_report.md)
- Privacy policy (EN/SW, Kenya DPA 2019): [docs/privacy.md](docs/privacy.md)
- DPIA: [docs/dpia.md](docs/dpia.md)
- Limitations: [docs/limitations.md](docs/limitations.md)
