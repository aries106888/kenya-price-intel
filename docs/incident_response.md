# Incident Response Runbook

## 1. Severity Levels
- **SEV-1 (Critical)**: Suspected PII breach (subscriber phone numbers), leaked signing/encryption key, unauthorized public alert broadcast, or compromised production container.
- **SEV-2 (High)**: Model manifest verification failure, SMS pumping spike, repeated webhook forgery attempts, or sustained auth brute force.
- **SEV-3 (Medium)**: Data source outage, stale data (> 7 days), or feedback poisoning burst quarantined.

## 2. Detection Signals
- `verify_audit_chain()` integrity failure or unexpected admin actions in `audit_logs`.
- `ArtifactVerificationError` when loading `models/manifest.json` or any LightGBM model file.
- Elevated 401/403/429 responses or `WebhookSecurityError` spikes.
- `MessagingBlockedError` volume spikes hitting daily caps.
- `pipeline_health` status `failed` or rising `stale_days`.

## 3. Immediate Containment (Kill Switches)
1. **Stop all outbound messaging**: Set `MESSAGING_KILL_SWITCH=true` and restart API/worker.
2. **Revoke compromised API keys**: Call `revoke_api_key(db, key_prefix)` for affected prefixes.
3. **Roll back compromised model**: Restore verified `models/previous_manifest.json` via `rollback_model()`.
4. **Rotate secrets**: Generate fresh 32-byte hex values for `API_KEY_PEPPER`, `MODEL_SIGNING_KEY`, `PHONE_ENCRYPTION_KEY`, `PHONE_HMAC_KEY`, and `SESSION_SECRET_KEY`.
5. **Isolate dashboard**: Restrict private network/VPN access or stop the `dashboard` container.

## 4. Eradication and Recovery
- Review `audit_logs` hash chain and preserve encrypted logs/database snapshots for investigation.
- Patch root cause, rotate all potentially exposed credentials, and re-sign model artifacts with the new `MODEL_SIGNING_KEY`.
- Run `pytest tests/security` and `pip-audit` before restoring traffic.
- Restore database from verified encrypted backup if integrity was impacted (`scripts/backup_restore_drill.py`).

## 5. Notification (Kenya Data Protection Act, 2019)
- For any confirmed personal data breach posing a real risk of harm to subscribers, prepare notification to Kenya's **Office of the Data Protection Commissioner (ODPC)** within **72 hours** of becoming aware of the breach (confirm exact legal obligations and wording with qualified legal counsel before sending).
- Notify affected subscribers promptly with clear plain-language guidance in English and Swahili.

## 6. Post-Incident Review
Within 5 business days, record timeline, root cause, blast radius, detection gap, and permanent preventive control in `docs/DECISIONS.md` and add a regression test.
