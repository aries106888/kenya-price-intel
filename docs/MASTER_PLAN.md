# Kenya Food Price Intelligence Platform - Master Plan

## Mission
Build, test, secure, and document a production-grade MVP of the Kenya Food Price Intelligence Platform:
1. Continuously track Kenyan food prices, weather, and related indicators from real sources only.
2. Forecast weekly prices 1 to 8 weeks ahead for maize, beans, and potatoes (configurable for additional commodities).
3. Detect and explain price, data, and regional anomalies, and generate actionable improvement reports.
4. Learn safely from new data and user feedback without model degradation or data poisoning.
5. Serve Kenyans directly via price alerts, best-market advice, USSD/SMS/WhatsApp in English and Swahili, and a county officials view.
6. Enforce defense-in-depth security across every layer, proven by automated tests.

## Non-Negotiable Constraints
- Real data only (synthetic data permitted only in tests and explicitly labeled).
- All external content (web pages, API responses, user messages, feedback) treated as untrusted data.
- Respect `robots.txt`, terms of use, and Kenya Data Protection Act, 2019 principles.
- No hardcoded secrets; all secrets via environment variables or git-ignored `.env`.
- Every automated decision (anomaly, alert, promotion, block, quarantine) logged with its reason.
- Strict phase gating: no phase starts until the prior phase's gate passes with real command output recorded in `docs/PROGRESS.md`.

## Phases, Deliverables, and Acceptance Criteria

### Phase 0: Security Foundation and Threat Model
- **Deliverables**: `docs/threat_model.md` (STRIDE, assets, actors, trust boundaries, entry points, abuse cases, controls, test mappings), `.gitignore`, `SECURITY.md`, git repo init, `.venv`, pinned `requirements.txt` with hashes, pre-commit config (ruff, bandit, detect-secrets), CycloneDX SBOM, CI workflow (`.github/workflows/ci.yml`).
- **Gate 0**: Pre-commit runs cleanly, security scans (ruff, bandit, pip-audit, secret scan) pass or findings are triaged, threat model complete.

### Phase 1: Data Collection
- **Deliverables**: `docs/kamis_notes.md` (from browser inspection of `https://kamis.kilimo.go.ke`), `config/counties.yaml`, `config/commodities.yaml`, `src/scrapers/http_client.py` (SSRF-safe allowlisted fetcher), `src/scrapers/kamis.py`, `src/scrapers/nasa_power.py`, `src/scrapers/worldbank_rtfp.py`, data quality report script.
- **Gate 1**: Real data on disk, quality report pasted, scraper unit tests pass with saved fixtures (no live calls in tests), SSRF and size-limit tests pass.

### Phase 2: Cleaning and Features
- **Deliverables**: `src/features/clean.py` (KES/kg normalization, weekly aggregation, max 2-week forward fill with flags, documented outlier quarantine), `src/features/build_features.py` (lags 1, 2, 4, 8, 52; rolling stats; calendar; rainfall 4/12w; temperature; pct change).
- **Gate 2**: Feature tests pass, strict no-leakage test passes.

### Phase 3: Modeling
- **Deliverables**: `src/models/baselines.py` (last value, seasonal naive), `src/models/train.py` (LightGBM per commodity, direct multi-horizon 1-8w, expanding-window CV, quantile intervals 10%/90%), `src/models/artifacts.py` (native LightGBM format + HMAC/Ed25519 signed `models/manifest.json` with SHA-256 verification).
- **Gate 3**: Metrics table (MAE, RMSE, MAPE) pasted, models beat seasonal baseline on maize (or root cause documented), tampered artifact rejection test passes.

### Phase 4: API
- **Deliverables**: `src/api/app.py`, routers, Pydantic v2 schemas, DB models (`src/db/`), Alembic migrations. Endpoints: `GET /health`, `/forecast`, `/markets`, `/commodities`, `/advice`, `/anomalies`, `/anomalies/{id}`, `/pipeline/status`. Auth and rate-limit DI hooks ready for Phase 11.
- **Gate 4**: API tests pass, sample responses pasted.

### Phase 5: Messaging and Dashboard
- **Deliverables**: `src/messaging/templates.py` (SMS < 160 chars, WhatsApp longer format, EN & SW, KES/kg, no unsafe claims), `dashboard/app.py` (Streamlit internal dashboard behind auth: history, forecast intervals, county table/map, model accuracy).
- **Gate 5**: Message tests (length, language, safety) pass.

### Phase 6: Near-Real-Time Pipeline
- **Deliverables**: `src/pipeline/scheduler.py` (APScheduler: KAMIS 6h, NASA POWER daily, World Bank weekly, optional KNBS/EPRA if allowed), job locking, provenance logging (`source`, `fetched_at`, `raw_hash`, `validation_status`), `pipeline_health` table, graceful degradation with staleness flag.
- **Gate 6**: Scheduler runs, DB populates from real sources, failure-injection test proves graceful degradation.

### Phase 7: Anomaly Detection and Explanation
- **Deliverables**: `src/anomaly/detector.py` (data anomalies with quarantine, price anomalies via MAD/STL/forecast residuals/Isolation Forest, regional anomalies), `src/anomaly/explainer.py` (evidence-based contributing factors or "unexplained, needs human review"), dashboard anomaly feed page.
- **Gate 7**: Synthetic spike injection tests (labeled synthetic) detect spikes without flagging normal seasonality.

### Phase 8: Recommendations
- **Deliverables**: `src/recommend/market_advice.py` (best market net of configurable transport cost, sell/hold with uncertainty, buyer view, county early warnings), `src/recommend/weekly_report.py` (`reports/improvement_YYYY_WW.md` with worst segments, feature importance/drift, data gaps, ranked experiments, 4-week comparison).
- **Gate 8**: Sample advice and sample improvement report pasted.

### Phase 9: Safe Learning Loop
- **Deliverables**: `src/learning/drift.py` (PSI/KS data drift, rolling MAE performance drift), `src/learning/retrain.py` (champion/challenger promotion gate, versioned models + data snapshot hashes, one-command rollback), `src/learning/tracking.py` (forecast vs actual scoring), `src/learning/feedback.py` (unverified table, multi-reporter consensus, weight caps, sybil/spam/burst quarantine).
- **Gate 9**: Promotion, rollback, drift detection, and feedback poisoning resistance tests pass.

### Phase 10: Helping Kenyans (Access and Trust)
- **Deliverables**: `src/messaging/subscriptions.py` (opt-in, consent log, instant STOP, deletion), `src/messaging/alerts.py` (rate-limited, human review queue for high-severity public alerts), `src/messaging/ussd.py` + `docs/ussd_flow.md` (server-side state, sanitized input, length limits), `src/messaging/adapters.py` (simulator + Africa's Talking / WhatsApp interfaces), county officials weekly summary (CSV/PDF).
- **Gate 10**: End-to-end simulator run (subscribe, alert, STOP, USSD session) pasted.

### Phase 11: Security Hardening (Defense in Depth)
- **Deliverables**: `src/security/` (RBAC, salted-hash API keys with scopes/expiry, Argon2id + TOTP MFA + lockout for admin, CSRF, rate limiting, security headers, constant-time webhook verification + replay protection, anti-SMS-pumping caps + kill switch, AES-256-GCM phone encryption + keyed HMAC lookup, log redaction, hash-chained audit log), `deploy/` (Caddy/nginx TLS, hardened non-root Dockerfiles), `docs/incident_response.md`, `docs/privacy.md`, `docs/dpia.md`, `docs/security_report.md`, automated security test suite + schemathesis fuzzing.
- **Gate 11 (Security Gate)**: All security tests pass, zero high/critical dependency vulnerabilities, secret scan clean, `docs/security_report.md` complete.

### Phase 12: Reliability, Docs, and Delivery
- **Deliverables**: `docker-compose.yml`, Windows non-Docker runbook, `docs/limitations.md`, comprehensive `README.md`, fresh-environment end-to-end verification, final report.
- **Gate 12**: All tests pass and fresh environment reproduces outputs from `README.md`.

## Key Risks and Mitigations
1. **KAMIS availability / structure / robots.txt**: Inspect via browser first; if blocked or disallowed, document and fall back to World Bank RTFP / WFP / FAO GIEWS without fabricating data.
2. **Python 3.14 wheel compatibility**: Verify all ML/security packages install cleanly in `.venv`; document any version adjustments in `docs/DECISIONS.md`.
3. **Model performance on sparse markets**: Use hierarchical/county features and seasonal baselines; honestly report per-county accuracy and flag low-coverage counties.
4. **Feedback poisoning and SMS pumping**: Enforce strict unverified quarantine, consensus thresholds, weight caps, daily send caps, destination allowlists, and global kill switches.
