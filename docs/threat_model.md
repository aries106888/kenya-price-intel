# Threat Model - Kenya Food Price Intelligence Platform

## 1. System Overview and Assets
| Asset ID | Asset | Sensitivity | Impact if Compromised |
|---|---|---|---|
| A1 | Historical and live market price data | Medium | Bad forecasts, loss of trust, poor farmer/buyer decisions |
| A2 | Trained ML models and `models/manifest.json` | High | Arbitrary code execution (if unsafe load), manipulated forecasts |
| A3 | Subscriber phone numbers and consent records | Critical (PII, Kenya DPA 2019) | Privacy breach, regulatory fine, spam/harassment |
| A4 | API keys, webhook secrets, signing/encryption keys | Critical | Unauthorized access, SMS toll fraud, forged webhooks, model tampering |
| A5 | Admin and dashboard credentials + TOTP secrets | Critical | Full system takeover, unauthorized public alert broadcast |
| A6 | Audit log (`audit_logs` hash chain) | High | Cover-up of malicious actions, loss of non-repudiation |

## 2. Threat Actors
- **Anonymous external attacker**: Scans public API/webhooks for CVEs, injection, DoS, or model extraction.
- **Malicious subscriber / spammer**: Attempts SMS pumping (toll fraud), USSD/feedback spam, or IDOR against other subscribers.
- **Sybil / data poisoning attacker**: Floods user price feedback to shift forecasts or trigger false alerts.
- **Malicious or compromised data source**: Serves SSRF redirects, oversized payloads, malformed HTML/JSON, or prompt-injection strings.
- **Compromised dependency / supply chain**: Malicious PyPI package or tampered container base image.
- **Insider / rogue admin**: Attempts unauthorized model promotion, alert broadcast, or log tampering.

## 3. Trust Boundaries and Entry Points
1. **TB1 (Internet -> Reverse Proxy -> FastAPI)**: Public endpoints (`/health`, `/forecast`, `/markets`, `/commodities`, `/advice`, `/anomalies`), authenticated API endpoints, and provider webhooks (Africa's Talking / WhatsApp).
2. **TB2 (Private Network -> Streamlit Dashboard)**: Internal analyst/admin UI behind Argon2id + TOTP MFA + CSRF + private bind.
3. **TB3 (Scheduler / Scrapers -> External Sources)**: Outbound HTTP to KAMIS, NASA POWER, World Bank RTFP.
4. **TB4 (API / Scheduler -> Database & Model Store)**: Parameterized SQLAlchemy queries, encrypted PII, signed model artifacts.
5. **TB5 (CI/CD & Developer Workstation -> Repo & Artifacts)**: Pre-commit, `pip-audit`, `bandit`, `detect-secrets`, CycloneDX SBOM.

## 4. STRIDE Analysis and Abuse Cases

| ID | STRIDE | Threat / Abuse Case | Target | Control | Proving Test |
|---|---|---|---|---|---|
| T01 | Spoofing | Webhook forgery (fake SMS/USSD delivery or inbound message) | TB1 | Constant-time HMAC/signature check, timestamp + nonce replay window, optional provider IP allowlist | `tests/security/test_webhooks.py` |
| T02 | Spoofing | Credential stuffing / brute-force on admin/dashboard | TB2 | Argon2id password hashing, TOTP MFA, exponential lockout, secure HttpOnly/SameSite cookies | `tests/security/test_auth.py` |
| T03 | Tampering | Model file tampering / unsafe deserialization | TB4 | Native LightGBM text format (no pickle), SHA-256 + HMAC signed `models/manifest.json` verified before load, read-only model dir in prod | `tests/test_models.py::test_tampered_artifact_rejected` |
| T04 | Tampering | Data poisoning via user price feedback (Sybil/flood) | TB1/TB4 | Separate `unverified_feedback` table, plausible range check, multi-reporter consensus, per-reporter weight caps, burst quarantine | `tests/test_learning.py::test_feedback_poisoning_resistance` |
| T05 | Tampering | Fake price injection / unit error from external source | TB3/TB4 | Schema validation, unit/range sanity checks, 10x jump quarantine, provenance hashing | `tests/test_pipeline.py::test_invalid_data_quarantined` |
| T06 | Repudiation | Admin denies approving alert or promoting model | TB2/TB4 | Hash-chained `audit_logs` table recording actor, action, reason, timestamp, prev_hash | `tests/security/test_audit_log.py` |
| T07 | Info Disclosure | Subscriber phone numbers leaked in DB dump or logs | TB4 | AES-256-GCM encryption at rest, separate keyed HMAC for lookup, strict log masking | `tests/security/test_privacy_crypto.py` |
| T08 | Info Disclosure | BOLA/IDOR accessing another user's subscription | TB1 | Server-side ownership check bound to authenticated identity/token | `tests/security/test_authz_idor.py` |
| T09 | Info Disclosure | Stack traces, internal paths, or Swagger docs exposed | TB1 | Generic error handler, `docs_url=None` in prod, security headers | `tests/security/test_api_hardening.py` |
| T10 | DoS | API flooding, oversized payloads, or model extraction dumps | TB1 | Per-IP/key/phone rate limits, body/header size caps, pagination caps, coarse public outputs | `tests/security/test_rate_limits.py` |
| T11 | DoS / Fraud | SMS pumping (toll fraud) | TB1/TB3 | Per-number/day and global daily spend caps, Kenya (+254) allowlist, volume anomaly alert, global kill switch | `tests/security/test_sms_pumping.py` |
| T12 | Elevation | Scraper SSRF (redirect to `169.254.169.254` or localhost) | TB3 | Explicit domain allowlist, block private/loopback/link-local IPs, block cross-host redirects, response size & timeout caps | `tests/test_scrapers.py::test_ssrf_blocked` |
| T13 | Elevation | SQL injection, XSS, path traversal, mass assignment | TB1 | SQLAlchemy parameterized queries, Pydantic v2 strict schemas (`extra="forbid"`), path canonicalization | `tests/security/test_injection.py` |
| T14 | Supply Chain | Compromised PyPI dependency or leaked secret in git | TB5 | `pip-compile --generate-hashes`, `pip-audit`, CycloneDX SBOM, `bandit`, `ruff` S-rules, `detect-secrets` | CI workflow + `Gate 0` / `Gate 11` |
| T15 | Tampering / Prompt Injection | Prompt injection inside scraped HTML/JSON or user feedback | TB3/TB5 | Treat all external text as untrusted data; never `eval`/`exec`; sanitize/strip control chars; strict schema parsing | `tests/security/test_prompt_injection_data.py` |

## 5. Honest Security Statement
No system is unhackable. This platform is designed for prevention (least privilege, strict validation, encryption, signed artifacts), detection (hash-chained audit logs, anomaly/drift/volume alerts), containment (global messaging kill switch, key revocation, quarantine tables, model rollback), and recovery (encrypted backups, tested restore procedure, incident response runbook).
