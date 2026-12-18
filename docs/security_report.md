# Security Assessment Report (Gate 11)

Date: 2026-12-18
Platform: Kenya Food Price Intelligence Platform (MVP v0.1.0)

## 1. Automated Security Verification Summary
| Check | Command | Result |
|---|---|---|
| Linting & S-rules | `ruff check src tests dashboard scripts` | **PASS** (0 issues) |
| Type Checking | `mypy src` | **PASS** (0 issues across 46 source files) |
| SAST | `bandit -c pyproject.toml -r src dashboard scripts` | **PASS** (0 Low/Medium/High across 3,543 lines) |
| Dependency Audit | `pip-audit` | **PASS** (0 known vulnerabilities found) |
| Secret Scan | `detect-secrets scan` | **PASS** (`.secrets.baseline` clean, no secrets committed) |
| SBOM Generation | `cyclonedx-py environment` | **PASS** (`reports/sbom.cdx.json`) |
| Unit & Security Suite | `pytest` | **PASS** (36 passed, 0 failed) |
| API Fuzzing (Schemathesis) | Installed in `.venv` | **Documented**: run `schemathesis run http://127.0.0.1:8000/openapi.json` against live dev server |
| DAST (OWASP ZAP) | Not available in offline sandbox | **Documented**: run ZAP baseline scan via Docker `ghcr.io/zaproxy/zaproxy:stable zap-baseline.py -t http://host.docker.internal:8000` |

## 2. Threat Model Control Mapping (T01 to T15)
| ID | Threat | Control Implemented | Test Result |
|---|---|---|---|
| T01 | Webhook forgery / replay | Constant-time HMAC-SHA256, 300s timestamp window, nonce dedup (`src/security/webhooks.py`) | **PASS** (`test_webhook_signature_and_replay_protection`) |
| T02 | Credential stuffing | Argon2id password hashing, TOTP MFA, exponential lockout (`src/security/auth.py`, `dashboard/app.py`) | **PASS** (`test_login_lockout_backoff`) |
| T03 | Model tampering / unsafe load | Native LightGBM text format, SHA-256 + HMAC signed `models/manifest.json` (`src/models/artifacts.py`) | **PASS** (`test_tampered_artifact_and_manifest_rejected`) |
| T04 | Feedback poisoning / Sybil | Separate `unverified_feedback`, range/rate/burst quarantine, consensus band, bounded blend (`src/learning/feedback.py`) | **PASS** (`test_feedback_poisoning_resistance`) |
| T05 | Fake / corrupted source prices | Schema validation, plausible bounds, 10x jump quarantine, raw SHA-256 provenance (`src/pipeline/jobs.py`) | **PASS** (`test_provenance_dedup_and_10x_quarantine`) |
| T06 | Repudiation / log tampering | Hash-chained `audit_logs` (`src/security/audit.py`) | **PASS** (`test_audit_log_hash_chain_and_tamper_detection`) |
| T07 | Phone PII leakage | AES-256-GCM encryption at rest, keyed HMAC lookup, `mask_phone()` (`src/security/crypto.py`) | **PASS** (`test_phone_crypto_hmac_and_log_masking`) |
| T08 | BOLA / IDOR & unauthorized admin | Server-side RBAC (`require_role`), deny by default (`src/api/deps.py`) | **PASS** (`test_rbac_denies_unauthorized_role`) |
| T09 | Stack trace / docs disclosure | Generic 500 handler, `docs_url=None` in prod, security headers (`src/api/app.py`, `src/security/middleware.py`) | **PASS** (`test_security_headers_body_cap_and_prod_docs_disabled`) |
| T10 | DoS / scraping / oversized payload | Sliding-window rate limiter, 256 KB body cap, pagination caps (`src/security/middleware.py`) | **PASS** (`test_rate_limit_enforced`, 413 check) |
| T11 | SMS pumping (toll fraud) | `+254` allowlist, per-number/global daily caps, global kill switch (`src/messaging/adapters.py`) | **PASS** (`test_sms_pumping_and_kill_switch`) |
| T12 | Scraper SSRF | Domain allowlist, private/loopback/link-local IP block, redirect block, size/timeout cap (`src/scrapers/http_client.py`) | **PASS** (`test_ssrf_blocks_*`, `test_cross_host_redirect_blocked`, `test_size_limit_enforced_on_stream`) |
| T13 | SQLi / XSS / mass assignment | Parameterized SQLAlchemy ORM, Pydantic v2 `extra="forbid"`, length caps (`src/api/schemas.py`) | **PASS** (`test_sqli_xss_and_prompt_injection_payloads_safe`) |
| T14 | Supply chain compromise | Hash-pinned `requirements.txt` (138 pkgs), `pip-audit`, CycloneDX SBOM, `bandit`, `detect-secrets` | **PASS** (0 CVEs) |
| T15 | Prompt injection in scraped data | All external fields sanitized and stored strictly as data; no `eval`/`exec` | **PASS** (`test_kamis_fixture_parsing_and_prompt_injection_treated_as_data`) |

## 3. Residual Risks and Human Tasks
- No software is unhackable. Before public production launch:
  1. Commission an independent third-party penetration test.
  2. Complete legal review and ODPC registration (Kenya Data Protection Act, 2019).
  3. Provision production secrets in a dedicated secrets manager (never `.env` in git).
  4. Sign Africa's Talking / WhatsApp Cloud API contracts and configure webhook secrets.
  5. Place a DDoS/WAF layer (e.g. Cloudflare) in front of Caddy.
  6. Run OWASP ZAP baseline scan and Schemathesis fuzzing against staging.
