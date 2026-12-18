# Architecture and Engineering Decisions

## ADR-001: Python Environment and Packaging
- **Date**: 2026-12-18
- **Decision**: Use a local virtual environment (`.venv`) on the host Python 3.14.7 for development, while keeping code compatible with Python 3.11+ (used in Docker images `python:3.11-slim`). Use `pip-tools` (`pip-compile --generate-hashes`) to produce hash-pinned `requirements.txt` from `requirements.in`.
- **Reason**: Host has Python 3.14.7 installed; Docker targets Python 3.11 as specified in the tech stack. Hash-pinning prevents supply chain tampering.
- **Alternatives considered**: Poetry or uv. `pip-tools` directly produces standard `requirements.txt` with `--require-hashes` supported natively by `pip` and `pip-audit`.

## ADR-002: Database Engine (SQLite Dev / Postgres Prod)
- **Date**: 2026-12-18
- **Decision**: Use SQLAlchemy 2.0 ORM with Alembic migrations, defaulting to SQLite (`data/kenya_price_intel.db`) for local development and PostgreSQL for Docker/production via `DATABASE_URL`.
- **Reason**: Zero-setup local development and testing on Windows while maintaining production-grade schema parity and role separation in Postgres.
- **Alternatives considered**: Raw sqlite3 queries or DuckDB only. SQLAlchemy + Alembic gives parameterized queries by default (anti-SQLi) and clean migration history.

## ADR-003: Model Serialization and Integrity
- **Date**: 2026-12-18
- **Decision**: Save LightGBM models in native text format (`booster.save_model(...)`) rather than pickle/joblib, and verify every model file against a signed `models/manifest.json` (SHA-256 + HMAC-SHA256 using `MODEL_SIGNING_KEY` from environment).
- **Reason**: Pickle deserialization allows arbitrary code execution. Native LightGBM text format is data-only, and manifest signing prevents model tampering.
- **Alternatives considered**: ONNX or joblib with hash check. Native LightGBM text format requires no extra runtime dependencies and avoids pickle entirely.

## ADR-004: Secret Scanning Tool
- **Date**: 2026-12-18
- **Decision**: Use `detect-secrets` (Python-native, pip-installable with hash pinning) in pre-commit and CI, and support `gitleaks` in CI if available.
- **Reason**: `detect-secrets` installs cleanly via pip on Windows without requiring external Go binaries, ensuring reproducible local and CI secret scanning.
- **Alternatives considered**: `gitleaks` only.
